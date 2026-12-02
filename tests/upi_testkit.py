"""Shared helpers for the neutral UPI test suite.

The suite runs against ``tests/fixtures/upi_config.test.json`` copied into a
throwaway project at ``<temp>/tools/upi/upi_config.json`` (the engine's
project-override location).  The packaged default configuration at the
repository root is never used or modified by these tests.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ENGINE = REPO_ROOT / "upi.py"
TEST_CONFIG = Path(__file__).resolve().parent / "fixtures" / "upi_config.test.json"


def load_engine():
    spec = importlib.util.spec_from_file_location("upi_under_test", ENGINE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


upi = load_engine()


def load_test_config() -> dict:
    return json.loads(TEST_CONFIG.read_text(encoding="utf-8"))


def install_test_config(root: Path) -> Path:
    """Copy the complete test-only config to ``<root>/tools/upi/upi_config.json``."""
    target = root / "tools" / "upi" / "upi_config.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TEST_CONFIG, target)
    return target


def write_files(root: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# Neutral "orders" fixture.  Every file is synthetic; the same paths appear in
# tests/fixtures/upi_config.test.json's module_path_rules and critical flows.
# ---------------------------------------------------------------------------
BASE_FILES = {
    "backend/Orders/Api/OrderStatusController.cs": """using Orders.Application;

namespace Orders.Api;

[Route("api/orders")]
public class OrderStatusController
{
    private readonly IOrderStatusService _orderStatusService;

    public OrderStatusController(IOrderStatusService orderStatusService)
    {
        _orderStatusService = orderStatusService;
    }

    [HttpPut("{id:guid}/status")]
    public async Task<IActionResult> UpdateStatus(Guid id, OrderStatusRequest request)
    {
        return await _orderStatusService.UpdateStatusAsync(id, request.StatusId);
    }
}
""",
    "backend/Orders/Api/OrderReportController.cs": """using Orders.Application;

namespace Orders.Api;

[Route("api/orders")]
public class OrderReportController
{
    private readonly IOrderReportService _orderReportService;

    public OrderReportController(IOrderReportService orderReportService)
    {
        _orderReportService = orderReportService;
    }

    [HttpPut("{orderId:guid}/status-reports/{reportId:guid}")]
    public async Task<IActionResult> UpdateReport(Guid orderId, Guid reportId)
    {
        return await _orderReportService.UpdateReportAsync(orderId, reportId);
    }
}
""",
    "backend/Orders/Application/IOrderStatusService.cs": """namespace Orders.Application;

public interface IOrderStatusService
{
    Task UpdateStatusAsync(Guid id, Guid statusId);
}
""",
    "backend/Orders/Application/OrderStatusService.cs": """using Orders.Persistence;

namespace Orders.Application;

public class OrderStatusService : IOrderStatusService
{
    private readonly OrderRepository _repository;

    public async Task UpdateStatusAsync(Guid id, Guid statusId)
    {
        await _repository.SaveStatusAsync(id, statusId);
        await this.SaveChangesAsync();
    }

    private Task SaveChangesAsync()
    {
        return Task.CompletedTask;
    }
}
""",
    "backend/Orders/Application/IOrderReportService.cs": """namespace Orders.Application;

public interface IOrderReportService
{
    Task UpdateReportAsync(Guid orderId, Guid reportId);
}
""",
    "backend/Orders/Application/OrderReportService.cs": """using Orders.Persistence;

namespace Orders.Application;

public class OrderReportService : IOrderReportService
{
    private readonly OrderRepository _repository;

    public async Task UpdateReportAsync(Guid orderId, Guid reportId)
    {
        await _repository.SaveReportAsync(orderId, reportId);
        await this.SaveChangesAsync();
    }

    private Task SaveChangesAsync()
    {
        return Task.CompletedTask;
    }
}
""",
    "backend/Orders/Persistence/OrderRepository.cs": """namespace Orders.Persistence;

public class OrderRepository
{
    public Task SaveStatusAsync(Guid id, Guid statusId)
    {
        return Task.CompletedTask;
    }

    public Task SaveReportAsync(Guid orderId, Guid reportId)
    {
        return Task.CompletedTask;
    }
}
""",
    "frontend/src/features/orders/components/OrderStatusPanel.tsx": """import { api } from "../../../shared/api";

export function OrderStatusPanel() {
  const statusLabel = "ready";
  return statusLabel;
}
""",
    "frontend/src/shared/api.ts": """export const api = () => 123;
""",
    "backend/Billing/PaymentService.cs": """namespace Billing.Application;

public class PaymentService
{
    public void SettlePayment()
    {
    }
}
""",
    "backend/Catalog/ProductService.cs": """namespace Catalog.Application;

public class ProductService
{
    public string DescribeProduct()
    {
        return "product";
    }
}
""",
    ".env": "SECRET=not-for-index\n",
}

STATUS_FLOW_FILES = {
    "frontend/src/features/orders/components/OrderStatusForm.tsx": """import { useUpdateOrderStatus } from "../api/orders";

export function OrderStatusForm() {
  const updateMutation = useUpdateOrderStatus("order-id");
  async function submit() {
    const statusId = "status-target";
    await updateMutation.mutateAsync({ statusId });
  }
  return submit;
}
""",
    "frontend/src/features/orders/api/orders.ts": """export function useUpdateOrderStatus(id: string) {
  return api.put(`/api/orders/${id}/status`, {});
}
""",
    "tests/OrderStatusChangeTests.cs": """namespace Orders.Tests;

public class OrderStatusChangeTests
{
    public async Task Updating_status_persists_the_new_value()
    {
        OrderStatusService service = CreateService();
        await service.UpdateStatusAsync(Guid.NewGuid(), new StatusId());
        Assert.True(true);
    }
}
""",
}

REPORT_FLOW_FILES = {
    "frontend/src/features/orders/OrderReportTabs.tsx": """import { useUpdateOrderReport } from "./api/orderReports";

export function OrderReportTabs() {
  const editingReport = true;
  const update = useUpdateOrderReport("order-id", "report-id");
  async function submit(input: object) {
    const reportId = "report-target";
    if (editingReport) await update.mutateAsync(input);
    return reportId;
  }
  return submit;
}
""",
    "frontend/src/features/orders/api/orderReports.ts": """export function useUpdateOrderReport(orderId: string, reportId: string) {
  return api.put(`/api/orders/${orderId}/status-reports/${reportId}`, {});
}
""",
    "tests/OrderReportPersistenceTests.cs": """namespace Orders.Tests;

public class OrderReportPersistenceTests
{
    public async Task Updating_draft_report_persists()
    {
        OrderReportService service = CreateService();
        var editedDraft = await service.UpdateReportAsync(Guid.NewGuid(), new ReportId());
        Assert.True(editedDraft != null);
    }
}
""",
}

STATUS_GOLDEN_PATHS = {
    "frontend/src/features/orders/components/OrderStatusForm.tsx",
    "frontend/src/features/orders/api/orders.ts",
    "backend/Orders/Api/OrderStatusController.cs",
    "backend/Orders/Application/IOrderStatusService.cs",
    "backend/Orders/Application/OrderStatusService.cs",
    "tests/OrderStatusChangeTests.cs",
}

REPORT_GOLDEN_PATHS = {
    "frontend/src/features/orders/OrderReportTabs.tsx",
    "frontend/src/features/orders/api/orderReports.ts",
    "backend/Orders/Api/OrderReportController.cs",
    "backend/Orders/Application/IOrderReportService.cs",
    "backend/Orders/Application/OrderReportService.cs",
    "tests/OrderReportPersistenceTests.cs",
}
