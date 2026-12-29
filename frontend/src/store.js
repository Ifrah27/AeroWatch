import { createContext, useContext } from "react";

export const Store = createContext(null);
export const useStore = () => useContext(Store);

export const EMPTY_OVERRIDES = { disabled: [], closes: "", thresholds: {} };
export const EMPTY_REPLAY = { position: 1, injected: [] };
