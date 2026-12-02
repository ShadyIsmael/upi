namespace Orders.Application.Services;

public interface IOrderStatusService
{
    Task UpdateStatusAsync(Guid orderId, string status);
}
