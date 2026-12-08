'use strict';
(() => {
  const message = document.querySelector('#form-message');
  let initialized = false;
  let submitting = false;
  async function signedIn(response) {
    if (submitting) return;
    submitting = true;
    message.textContent = 'Signing you in…';
    try {
      const result = await fetch('/auth/google', {
        method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': document.querySelector('meta[name="csrf-token"]').content},
        body: JSON.stringify({credential: response.credential})
      });
      const data = await result.json();
      if (!result.ok) throw new Error(data.error?.message || 'Sign-in failed. Please try again.');
      window.location.assign('/app');
    } catch (error) {
      message.textContent = error.message;
      submitting = false;
    }
  }
  function initialize() {
    if (initialized || !window.google?.accounts?.id) return;
    initialized = true;
    google.accounts.id.initialize({
      client_id: document.querySelector('meta[name="google-client-id"]').content,
      nonce: document.querySelector('meta[name="login-nonce"]').content,
      callback: signedIn, auto_select: false
    });
    google.accounts.id.renderButton(document.querySelector('#google-signin'), {
      type: 'standard', theme: 'outline', size: 'large', text: 'continue_with', shape: 'pill', width: 280
    });
    message.textContent = '';
  }
  window.addEventListener('google-ready', initialize);
  initialize();
  setTimeout(() => {
    if (!initialized) message.textContent = 'Google sign-in could not load. Check your connection and reload this page.';
  }, 15000);
})();
