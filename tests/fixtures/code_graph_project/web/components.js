import { fetchTotal } from './api.js';

export function renderTotal() {
  return fetchTotal();
}

export class Widget {
  mount() {
    return renderTotal();
  }
}
