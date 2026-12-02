using Orders.Domain;

namespace Orders.Application.Services;

public interface IOrderPlacementService
{
    Task<Order> PlaceAsync(Guid customerId);
}
