using Orders.Domain;

namespace Orders.Persistence.Repositories;

public class OrderRepository
{
    public Order? Find(Guid id)
    {
        return null;
    }

    public void Save(Order order)
    {
    }

    public Task SaveChangesAsync()
    {
        return Task.CompletedTask;
    }
}
