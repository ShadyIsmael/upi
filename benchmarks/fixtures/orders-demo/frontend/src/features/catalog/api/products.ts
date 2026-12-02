import { api } from "../../../shared/api/client";

export function useProducts() {
  return api.get("/api/catalog/products");
}
