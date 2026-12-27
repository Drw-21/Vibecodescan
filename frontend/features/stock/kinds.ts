export const REMOVAL_KINDS = {
  damaged: "Damaged",
  expired: "Expired",
  lost: "Lost or stolen",
  own_use: "Used by the business",
} as const;
export const ADDING_KINDS = {
  opening: "Stock I already had",
  found: "Found extra",
} as const;

export const KIND_NAMES: Record<string, string> = {
  ...REMOVAL_KINDS,
  ...ADDING_KINDS,
  opening: "Opening stock",
  count: "Count",
  sale: "Sold",
  sale_return: "Returned by a customer",
  purchase: "Received from a supplier",
  purchase_return: "Returned to a supplier",
  transfer_out: "Sent to another branch",
  transfer_in: "Received from another branch",
  shortage: "Shortage settled",
  batch_match: "Matched to a batch",
  cost_correction: "Cost corrected",
};
