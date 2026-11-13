/** Sáu màu trầm cho dải màu lớp (class-color-0..5 trong styles.css), cố định theo id lớp. */
export function classColor(id: string) {
  return (
    [...id].reduce((hash, char) => (hash * 31 + char.charCodeAt(0)) >>> 0, 0) %
    6
  );
}
