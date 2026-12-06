import { config } from "../config";
import { Account } from "../domain/account";

export interface PostingInput {
  accountId: string;
  direction: "debit" | "credit";
  amount: number;
  requestKey: string;
}

export class PostingValidator {
  validate(input: PostingInput, account: Account | undefined): string[] {
    const errors: string[] = [];
    if (!account) {
      errors.push(`unknown account ${input.accountId}`);
    }
    if (!(input.amount > 0)) {
      errors.push("amount must be positive");
    }
    if (input.amount > config.maxAmount) {
      errors.push("amount exceeds configured maximum");
    }
    if (!input.requestKey) {
      errors.push("requestKey is required");
    }
    return errors;
  }
}
