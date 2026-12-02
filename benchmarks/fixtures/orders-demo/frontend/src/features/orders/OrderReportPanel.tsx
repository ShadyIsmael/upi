import { useUpdateOrderReport } from "./api/orderReports";

export function OrderReportPanel() {
  const update = useUpdateOrderReport("order-1", "report-1");
  const reportId = "report-1";
  async function save() {
    await update.mutateAsync({ reportId });
  }
  return <button onClick={save}>Save report</button>;
}
