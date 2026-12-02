using Orders.Persistence.Repositories;

namespace Orders.Application.Services;

public class OrderReportService : IOrderReportService
{
    private readonly OrderRepository _repository;

    public async Task UpdateReportAsync(Guid orderId, Guid reportId)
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
