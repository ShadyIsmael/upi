import { api } from "../../../shared/api/client";

export function usePlaceOrder() {
  return api.post("/api/orders", {});
}

export function useUpdateOrderStatus(id: string) {
  return api.put(`/api/orders/${id}/status`, {});
}
