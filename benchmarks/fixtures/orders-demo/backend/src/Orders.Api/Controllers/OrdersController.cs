using Orders.Application.Services;

namespace Orders.Api.Controllers;

[Route("api/orders")]
public class OrdersController
{
    private readonly IOrderPlacementService _orderPlacementService;
    private readonly IOrderStatusService _orderStatusService;

    public OrdersController(IOrderPlacementService orderPlacementService,
                            IOrderStatusService orderStatusService)
    {
        _orderPlacementService = orderPlacementService;
        _orderStatusService = orderStatusService;
    }

    [HttpPost("")]
    public async Task<IActionResult> Place(Guid customerId)
    {
        return await _orderPlacementService.PlaceAsync(customerId);
    }

    [HttpPut("{id:guid}/status")]
    public async Task<IActionResult> UpdateStatus(Guid id, string status)
    {
        return await _orderStatusService.UpdateStatusAsync(id, status);
    }
}
