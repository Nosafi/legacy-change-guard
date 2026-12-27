'use strict';
const React = require('react');
const {calculateOrder} = require('./order.js');

function OrderPanel() {
  const [quantity, setQuantity] = React.useState(1);
  const order = calculateOrder({price: 10, quantity});
  return React.createElement(
    'section',
    {id: 'order-panel', 'data-total': String(order.total)},
    React.createElement(
      'button',
      {
        id: 'order-button',
        type: 'button',
        'data-quantity': String(quantity),
        onClick: () => setQuantity(current => current + 1),
      },
      'Add order',
    ),
    React.createElement(
      'span',
      {id: 'order-summary', role: 'status'},
      `Quantity: ${quantity}; Total: ${order.total}`,
    ),
  );
}

module.exports = {OrderPanel};
