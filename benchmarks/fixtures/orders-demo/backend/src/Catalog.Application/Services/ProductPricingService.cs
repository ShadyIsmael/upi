using Catalog.Persistence.Repositories;
using Orders.Domain;

namespace Catalog.Application.Services;

public class ProductPricingService
{
    private readonly ProductRepository _repository;

    public ProductPricingService(ProductRepository repository)
    {
        _repository = repository;
    }

    public decimal QuoteTotal(Order order)
    {
        var product = _repository.Find(order.Id);
        return product?.Price ?? 0m;
    }
}
