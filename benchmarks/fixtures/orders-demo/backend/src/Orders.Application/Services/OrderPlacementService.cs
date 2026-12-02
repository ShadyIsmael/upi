using Catalog.Application.Services;
using Orders.Domain;
using Orders.Persistence.Repositories;

namespace Orders.Application.Services;

public class OrderPlacementService : IOrderPlacementService
{
    private readonly OrderRepository _repository;
    private readonly ProductPricingService _pricingService;

    public OrderPlacementService(OrderRepository repository, ProductPricingService pricingService)
    {
        _repository = repository;
        _pricingService = pricingService;
    }

    public async Task<Order> PlaceAsync(Guid customerId)
    {
        var order = new Order { Id = Guid.NewGuid(), Status = "draft" };
        order.Total = _pricingService.QuoteTotal(order);
        _repository.Save(order);
        await this.SaveChangesAsync();
        return order;
    }

    private Task SaveChangesAsync()
    {
        return Task.CompletedTask;
    }
}
