import { createContext, useContext } from "react";
import type { FactoryApi, SecretStore } from "../factory/ports";
import type { ChangeFeed } from "./changeFeed";

export interface Services {
  api: FactoryApi;
  secrets: SecretStore;
  changes: ChangeFeed;
}

export const ServicesContext = createContext<Services | null>(null);

export function useServices(): Services {
  const services = useContext(ServicesContext);
  if (services === null) throw new Error("no services are provided");
  return services;
}
