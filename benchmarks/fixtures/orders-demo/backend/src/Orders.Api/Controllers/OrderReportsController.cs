using Orders.Application.Services;

namespace Orders.Api.Controllers;

[Route("api/orders")]
public class OrderReportsController
{
    private readonly IOrderReportService _orderReportService;

    public OrderReportsController(IOrderReportService orderReportService)
    {
        _orderReportService = orderReportService;
    }

    [HttpPut("{orderId:guid}/status-reports/{reportId:guid}")]
    public async Task<IActionResult> UpdateReport(Guid orderId, Guid reportId)
    {
        return await _orderReportService.UpdateReportAsync(orderId, reportId);
    }
}
