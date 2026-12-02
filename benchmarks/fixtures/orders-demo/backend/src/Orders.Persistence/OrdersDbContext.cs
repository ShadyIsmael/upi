using Orders.Domain;

namespace Orders.Persistence;

public class OrdersDbContext
{
    public DbSet<Order> Orders { get; set; }
    public DbSet<OrderLine> OrderLines { get; set; }
}
