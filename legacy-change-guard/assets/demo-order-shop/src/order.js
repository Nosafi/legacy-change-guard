'use strict';

function round(value) {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

function orderError(message, code) {
  const error = new Error(message);
  error.name = 'OrderError';
  error.code = code;
  return error;
}

function calculateOrder({price, quantity = 1, discounts = [], taxRate = 0.2, currency = 'USD'} = {}) {
  if (typeof price !== 'number' || !Number.isFinite(price) || price < 0) {
    throw orderError('price must be a finite non-negative number', 'E_PRICE');
  }
  if (!Number.isInteger(quantity) || quantity < 1) {
    throw orderError('quantity must be a positive integer', 'E_QUANTITY');
  }
  const subtotal = round(price * quantity);
  const loyaltyDiscount = discounts.includes('loyalty') ? round(subtotal * 0.1) : 0;
  const afterLoyalty = round(subtotal - loyaltyDiscount);
  const couponDiscount = discounts.includes('coupon5') ? 5 : 0;
  const discounted = round(afterLoyalty - couponDiscount);
  const tax = round(discounted * taxRate);
  return {
    subtotal,
    loyaltyDiscount,
    couponDiscount,
    total: round(discounted + tax),
    currency,
  };
}

module.exports = {calculateOrder, round};
