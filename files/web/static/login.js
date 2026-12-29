'use strict';

document.getElementById('login').addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = document.getElementById('message');
  const field = document.getElementById('password');
  message.textContent = '';
  try {
    const response = await fetch('/api/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({password: field.value}),
    });
    if (response.ok) {
      location.reload();
      return;
    }
    message.textContent = response.status === 429 ?
      'Too many attempts, wait a minute.' : 'Wrong password.';
  } catch (error) {
    message.textContent = 'No connection to the board.';
  }
  field.select();
});
