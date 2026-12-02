import { api } from "../../../shared/api/client";

export function useUpdateOrderReport(orderId: string, reportId: string) {
  return api.put(`/api/orders/${orderId}/status-reports/${reportId}`, {});
}
