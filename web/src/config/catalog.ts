// Catalog CSV dùng chung giữa các module (dataset append + đồng bộ Postgres).
// Resolve a relative ITEMS_CSV from web/, as the Python release tools do.
import path from "node:path";

const REPO_ROOT = path.resolve(__dirname, "..", "..", "..");

export const ITEMS_CSV = path.resolve(REPO_ROOT, "web", process.env.ITEMS_CSV || "../var/data/web_items.csv");
