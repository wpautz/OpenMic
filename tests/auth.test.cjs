const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const code = fs.readFileSync('app/static/js/auth.js', 'utf8');

(async () => {
  const fields = {
    '#form-message': {textContent: ''}, '#google-signin': {},
    'meta[name="csrf-token"]': {content:'csrf-test'},
    'meta[name="login-nonce"]': {content:'nonce-test'},
    'meta[name="google-client-id"]': {content:'client-test'}
  };
  const events = {}, locations = [], requests = [];
  let options, renders = 0, success = false;
  const google = {accounts:{id:{initialize: value => {options=value;}, renderButton: () => {renders++;}}}};
  const window = {google,addEventListener:(event,fn)=>{events[event]=fn;},location:{assign:url=>locations.push(url)}};
  vm.runInNewContext(code, {window,google,document:{querySelector:s=>fields[s]},setTimeout:()=>{},
    fetch:async(url,options)=>{requests.push({url,options});return {ok:success,json:async()=>success?{redirect:'/app'}:{error:{message:'Reload and try again'}}};}
  });
  assert.equal(options.nonce,'nonce-test');
  assert.equal(options.client_id,'client-test');
  events['google-ready']();assert.equal(renders,1);
  await options.callback({credential:'signed-google-token'});
  assert.equal(fields['#form-message'].textContent,'Reload and try again');
  assert.equal(locations.length,0);
  success=true;
  await options.callback({credential:'signed-google-token'});
  assert.equal(requests[1].url,'/auth/google');
  assert.equal(requests[1].options.headers['X-CSRF-Token'],'csrf-test');
  assert.equal(JSON.parse(requests[1].options.body).credential,'signed-google-token');
  assert.equal(locations[0],'/app');
  console.log('Google button initialization, nonce, CSRF, error recovery and sign-in navigation passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
