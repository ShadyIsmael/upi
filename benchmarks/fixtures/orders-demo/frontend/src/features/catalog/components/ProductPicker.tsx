import { useProducts } from "../api/products";

export function ProductPicker(props: { onPick: () => void }) {
  const products = useProducts();
  return <button onClick={props.onPick}>{products.length}</button>;
}
