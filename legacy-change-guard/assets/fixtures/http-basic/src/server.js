'use strict';
const http = require('node:http');

function json(response, status, value) {
  response.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'x-contract': 'v1',
  });
  response.end(JSON.stringify(value));
}

function createServer() {
  return http.createServer(async (request, response) => {
    const url = new URL(request.url, 'http://127.0.0.1');
    if (url.pathname === '/order' && request.method === 'GET') {
      json(response, 200, {total: 53.97, currency: 'USD'});
      return;
    }
    if (url.pathname === '/order' && request.method === 'POST') {
      let input = '';
      for await (const chunk of request) input += chunk;
      const order = JSON.parse(input);
      json(response, 201, {total: order.price * order.quantity, currency: 'USD'});
      return;
    }
    if (url.pathname === '/error') {
      json(response, 422, {error: {name: 'OrderError', message: 'Invalid order'}});
      return;
    }
    if (url.pathname === '/headers') {
      response.writeHead(200, {
        'content-type': 'text/plain; charset=utf-8',
        'x-repeat': ['first', 'second'],
        'set-cookie': ['a=1; Path=/', 'b=2; Path=/'],
      });
      response.end('headers-ok');
      return;
    }
    if (url.pathname === '/external') {
      try {
        await fetch('https://external.test/never-allowed');
        json(response, 500, {error: 'unexpected network success'});
      } catch (error) {
        json(response, 500, {error: error.code});
      }
      return;
    }
    json(response, 404, {error: 'not found'});
  });
}

module.exports = {createServer};
