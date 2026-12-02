namespace Billing.Domain;

public class Invoice
{
    public Guid Id { get; set; }
    public decimal Amount { get; set; }
}
