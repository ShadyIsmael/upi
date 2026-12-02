using Orders.Persistence.Repositories;

namespace Orders.Application.Services;

public class OrderStatusService : IOrderStatusService
{
    private readonly OrderRepository _repository;

    public async Task UpdateStatusAsync(Guid orderId, string status)
    {
        var order = _repository.Find(orderId);
        _repository.Save(order);
        await this.SaveChangesAsync();
    }

    private Task SaveChangesAsync()
    {
        return Task.CompletedTask;
    }
}
