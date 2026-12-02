import { usePlaceOrder } from "../api/orders";
import { ProductPicker } from "../../catalog/components/ProductPicker";

export function OrderPlacementForm() {
  const placement = usePlaceOrder();
  async function submit() {
    const customerId = "customer-1";
    await placement.mutateAsync({ customerId });
  }
  return <ProductPicker onPick={submit} />;
}
