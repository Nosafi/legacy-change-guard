'use strict';
const React = require('react');

function OrderButton({initial = 0}) {
  const [count, setCount] = React.useState(initial);
  return React.createElement(
    'button',
    {
      id: 'order-button',
      type: 'button',
      'data-count': String(count),
      disabled: count >= 2,
      onClick: () => setCount(current => current + 1),
    },
    count === 0 ? 'Add order' : `Orders: ${count}`,
  );
}

module.exports = {OrderButton};
