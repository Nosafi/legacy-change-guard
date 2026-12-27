export function add(a: number, b: number): number {
  return a + b;
}

export class Box {
  value: number;

  constructor(value: number) {
    this.value = value;
  }

  increment(): number {
    this.value += 1;
    return this.value;
  }
}
