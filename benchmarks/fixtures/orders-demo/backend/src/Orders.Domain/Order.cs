namespace Orders.Domain;

public class Order
{
    public Guid Id { get; set; }
    public decimal Total { get; set; }
    public string Status { get; set; } = "draft";
}
