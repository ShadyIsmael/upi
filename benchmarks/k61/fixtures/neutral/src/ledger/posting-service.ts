import { Account } from "../domain/account";
import { LedgerEntry } from "../domain/entry";
import { AuditLog } from "./audit-log";
import { LedgerRepository } from "./ledger-repository";
import { PostingInput, PostingValidator } from "./posting-validator";

export class PostingValidationError extends Error {
  constructor(public readonly errors: string[]) {
    super(`posting rejected: ${errors.join("; ")}`);
  }
}

export class PostingService {
  constructor(
    private readonly repo: LedgerRepository,
    private readonly validator: PostingValidator,
    private readonly audit: AuditLog,
    private readonly lookupAccount: (id: string) => Account | undefined,
  ) {}

  post(input: PostingInput): LedgerEntry {
    const errors = this.validator.validate(input, this.lookupAccount(input.accountId));
    if (errors.length > 0) {
      throw new PostingValidationError(errors);
    }
    const entry: LedgerEntry = {
      entryId: this.repo.nextEntryId(),
      accountId: input.accountId,
      direction: input.direction,
      amount: input.amount,
      currency: "USD",
      requestKey: input.requestKey,
      createdAt: new Date().toISOString(),
    };
    this.repo.insert(entry);
    this.audit.record(entry);
    return entry;
  }
}
