namespace Orders.Application.Services;

public interface IOrderReportService
{
    Task UpdateReportAsync(Guid orderId, Guid reportId);
}
