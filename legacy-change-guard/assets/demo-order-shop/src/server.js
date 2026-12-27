'use strict';
const http = require('node:http');
const {calculateOrder} = require('./order.js');

function createServer() {
  return http.createServer(async (request, response) => {
    const url = new URL(request.url, 'http://127.0.0.1');
    if (url.pathname !== '/order' || !['GET', 'POST'].includes(request.method)) {
      response.writeHead(404, {'content-type': 'application/json; charset=utf-8'});
      response.end(JSON.stringify({error: 'not found'}));
      return;
    }
    let input = '';
    for await (const chunk of request) input += chunk;
    try {
      const order = request.method === 'POST' && input ? JSON.parse(input) : {price: 10};
      const result = calculateOrder(order);
      response.writeHead(201, {
        'content-type': 'application/json; charset=utf-8',
        'x-order-contract': 'v1',
      });
      response.end(JSON.stringify(result));
    } catch (error) {
      response.writeHead(422, {'content-type': 'application/json; charset=utf-8'});
      response.end(JSON.stringify({
        error: {name: error.name, message: error.message, code: error.code},
      }));
    }
  });
}

if (require.main === module) createServer().listen(3000, '127.0.0.1');
module.exports = {createServer};
