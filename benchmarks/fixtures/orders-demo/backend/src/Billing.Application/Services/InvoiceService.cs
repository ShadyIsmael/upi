using Billing.Domain;
using Billing.Persistence.Repositories;

namespace Billing.Application.Services;

public class InvoiceService
{
    private readonly InvoiceRepository _repository;

    public InvoiceService(InvoiceRepository repository)
    {
        _repository = repository;
    }

    public async Task IssueAsync(Guid orderId)
    {
        var invoice = new Invoice { Id = Guid.NewGuid(), Amount = 0m };
        _repository.Save(invoice);
        await this.SaveChangesAsync();
    }

    private Task SaveChangesAsync()
    {
        return Task.CompletedTask;
    }
}
