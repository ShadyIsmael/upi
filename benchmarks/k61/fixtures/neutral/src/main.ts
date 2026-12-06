import { config } from "./config";
import { Account } from "./domain/account";
import { AuditLog } from "./ledger/audit-log";
import { LedgerRepository } from "./ledger/ledger-repository";
import { PostingService } from "./ledger/posting-service";
import { PostingValidator } from "./ledger/posting-validator";
import { handleRequest } from "./server";

const accounts: Account[] = [
  { id: "acc-cash", kind: "asset", currency: "USD" },
  { id: "acc-payable", kind: "liability", currency: "USD" },
];

const repo = new LedgerRepository();
const service = new PostingService(
  repo,
  new PostingValidator(),
  new AuditLog(),
  (id) => accounts.find((account) => account.id === id),
);

const response = handleRequest(service, {
  method: "POST",
  url: "/ledger/entries",
  body: { accountId: "acc-cash", direction: "debit", amount: 250, requestKey: "seed-1" },
});

console.log(JSON.stringify({ config, response }, null, 2));
