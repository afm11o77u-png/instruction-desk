(() => {
  const form = document.querySelector('#login-form');
  const error = document.querySelector('#error');
  form.onsubmit = async (e) => {
    e.preventDefault();
    error.textContent = '';
    const data = Object.fromEntries(new FormData(form));
    const submit = form.querySelector('[type=submit]');
    submit.disabled = true;
    try {
      const r = await fetch('/api/customer-login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Desk-Request': '1' },
        body: JSON.stringify(data),
      });
      const body = await r.json();
      if (!r.ok) throw Error(body.error || 'ログインIDまたはパスワードが違うか、利用停止されています。');
      location.href = '/request-web';
    } catch (err) {
      error.textContent = err.message;
    } finally {
      submit.disabled = false;
    }
  };
})();
