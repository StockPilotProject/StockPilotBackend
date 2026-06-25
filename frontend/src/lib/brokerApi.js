import { apiGet, apiSend } from "./client";

export const listAvailableBrokers = () => apiGet("/broker/available");
export const getBrokerStatus = () => apiGet("/broker/status");
export const connectBroker = (broker) => apiSend("/broker/connect", "POST", { broker });
export const syncBroker = (broker) => apiSend("/broker/sync", "POST", { broker });
export const disconnectBroker = (broker) => apiSend("/broker/disconnect", "POST", { broker });

// Robinhood OAuth: returns an authorization URL to redirect the user to.
export const robinhoodConnect = () => apiSend("/broker/robinhood/connect", "POST");
