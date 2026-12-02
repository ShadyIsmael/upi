import { useUpdateOrderStatus } from "../api/orders";

export function OrderStatusPanel() {
  const update = useUpdateOrderStatus("order-1");
  async function save() {
    await update.mutateAsync("confirmed");
  }
  return <button onClick={save}>Save status</button>;
}
