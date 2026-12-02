namespace Catalog.Domain;

public class Product
{
    public Guid Id { get; set; }
    public string Name { get; set; } = "product";
    public decimal Price { get; set; }
}
