// Chạy ở CloudFront, trước mọi yêu cầu. Chưa đăng nhập thì chỉ thấy trang đăng nhập.
// Mật khẩu được kiểm tra tại đây và bị bỏ khỏi yêu cầu, nên không bao giờ đi qua đoạn HTTP từ CloudFront tới máy EC2.
// Kho khóa (web-user.sh ghi, không nằm trong state của Terraform):
//   origin-key   máy EC2 chỉ trả lời yêu cầu có khóa này, nên không đi vòng qua CloudFront được
//   session-key  ký cookie đăng nhập
//   user.<tên>   "<muối>:<sha256(muối + mật khẩu)>"
//   access-key, access-aud   chỉ khi tên miền đứng sau Cloudflare Access: người đã đăng nhập ở đó không phải đăng nhập nữa
// Lỗi hay thiếu khóa thì từ chối, không cho qua.
import cf from 'cloudfront';
const crypto = require('crypto');
const store = cf.kvs();

const COOKIE = '__Host-bloodcast';
const HOURS = 12;
const OPEN = /^\/bar\/(login\.(html|css|js)|icon\.svg)$/; // đúng những tệp mà trang đăng nhập cần
const NAME = /^[a-z0-9-]{1,32}$/;

function answer(status, text, body, headers) {
  const all = { 'cache-control': { value: 'no-store' }, 'content-type': { value: 'application/json' } };
  Object.keys(headers || {}).forEach((name) => { all[name] = { value: headers[name] }; });
  return { statusCode: status, statusDescription: text, headers: all, body: { encoding: 'text', data: JSON.stringify(body) } };
}

// Thời gian so không phụ thuộc vào chỗ khác nhau đầu tiên.
function same(a, b) {
  if (a.length !== b.length) return false;
  let difference = 0;
  for (let i = 0; i < a.length; i++) difference |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return difference === 0;
}

async function record(name) {
  if (!NAME.test(name)) return null;
  const key = `user.${name}`;
  return (await store.exists(key)) ? await store.get(key) : null;
}

// Chữ ký gồm cả bản ghi của người dùng: đổi mật khẩu hay xóa người dùng thì cookie cũ hết hiệu lực ngay.
async function sign(name, until, known) {
  return crypto.createHmac('sha256', await store.get('session-key')).update(`${name}.${until}.${known}`).digest('hex');
}

async function login(request) {
  const given = request.headers.authorization ? request.headers.authorization.value : '';
  const refused = answer(401, 'Unauthorized', { message: 'Sai tên hoặc mật khẩu.' });
  if (request.method !== 'POST' || given.indexOf('Basic ') !== 0) return refused;
  const pair = Buffer.from(given.slice(6), 'base64').toString('utf8');
  const cut = pair.indexOf(':');
  const name = pair.slice(0, cut);
  const known = cut > 0 ? await record(name) : null;
  if (!known) return refused;
  const parts = known.split(':');
  if (!same(crypto.createHash('sha256').update(parts[0] + pair.slice(cut + 1)).digest('hex'), parts[1])) return refused;
  const until = Math.floor(Date.now() / 1000) + HOURS * 3600;
  const reply = answer(200, 'OK', { name: name });
  // Không có Max-Age: đóng trình duyệt là hết phiên.
  reply.cookies = {};
  reply.cookies[COOKIE] = { value: `${name}.${until}.${await sign(name, until, known)}`, attributes: 'Path=/; Secure; HttpOnly; SameSite=Lax' };
  return reply;
}

async function signedIn(request) {
  const cookie = request.cookies[COOKIE];
  const parts = cookie ? cookie.value.split('.') : [];
  if (parts.length !== 3 || !/^\d{10}$/.test(parts[1]) || Number(parts[1]) * 1000 < Date.now()) return false;
  const known = await record(parts[0]);
  return known !== null && same(await sign(parts[0], parts[1], known), parts[2]);
}

// Cloudflare tự gắn access-key vào yêu cầu nó chuyển tới, ghi đè giá trị người xem gửi; ai gọi thẳng CloudFront thì không có.
// Phiên của Access được xem thêm (đúng ứng dụng, còn hạn) để lỡ Access bị tắt thì trang đóng lại chứ không mở ra. Chữ ký của
// phiên không kiểm tra được ở đây (CloudFront không có RSA), nên một mình phiên không bao giờ đủ.
async function throughAccess(request) {
  const key = request.headers['x-bloodcast-access'];
  const session = request.headers['cf-access-jwt-assertion'];
  if (!key || !session || !(await store.exists('access-key')) || !(await store.exists('access-aud'))) return false;
  const wanted = await store.get('access-key');
  if (wanted.length < 32 || !same(key.value, wanted)) return false;
  let claims;
  try {
    claims = JSON.parse(Buffer.from(session.value.split('.')[1], 'base64url').toString('utf8'));
  } catch (error) {
    return false;
  }
  return [].concat(claims.aud).indexOf(await store.get('access-aud')) >= 0 && claims.exp * 1000 > Date.now();
}

async function handler(event) {
  const request = event.request;
  try {
    if (request.uri === '/bar/login') return await login(request);
    if (!OPEN.test(request.uri) && !(await throughAccess(request)) && !(await signedIn(request))) {
      const to = request.headers['sec-fetch-dest'];
      if (request.method === 'GET' && to && to.value === 'document') {
        const next = /^\/[\w\/-]*$/.test(request.uri) && request.uri.indexOf('//') < 0 ? request.uri : '/';
        return answer(302, 'Found', {}, { location: `/bar/login.html?next=${encodeURIComponent(next)}` });
      }
      return answer(401, 'Unauthorized', { message: 'Cần đăng nhập.' });
    }
    delete request.cookies[COOKIE];
    delete request.cookies.CF_Authorization;
    ['authorization', 'x-bloodcast-access', 'cf-access-jwt-assertion', 'cf-access-authenticated-user-email'].forEach((name) => { delete request.headers[name]; });
    request.headers['x-bloodcast-origin'] = { value: await store.get('origin-key') };
    return request;
  } catch (error) {
    return answer(503, 'Service Unavailable', { message: 'Chưa sẵn sàng.' });
  }
}
