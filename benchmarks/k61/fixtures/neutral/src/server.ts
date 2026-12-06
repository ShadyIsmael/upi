import { PostingService, PostingValidationError } from "./ledger/posting-service";

export interface Request {
  method: string;
  url: string;
  body: unknown;
}

export interface Response {
  status: number;
  body: unknown;
}

export function handleRequest(service: PostingService, request: Request): Response {
  if (request.method === "POST" && request.url === "/ledger/entries") {
    try {
      const entry = service.post(request.body as never);
      return { status: 201, body: entry };
    } catch (error) {
      if (error instanceof PostingValidationError) {
        return { status: 422, body: { errors: error.errors } };
      }
      throw error;
    }
  }
  return { status: 404, body: { error: "not found" } };
}
