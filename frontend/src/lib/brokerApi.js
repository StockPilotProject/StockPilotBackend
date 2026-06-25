import { apiGet, apiSend } from "./client";

export const listAvailableBrokers = () => apiGet("/broker/available");
export const getBrokerStatus = () => apiGet("/broker/status");
export const connectBroker = (broker) => apiSend("/broker/connect", "POST", { broker });
export const syncBroker = (broker) => apiSend("/broker/sync", "POST", { broker });
export const disconnectBroker = (broker) => apiSend("/broker/disconnect", "POST", { broker });
