import { expect, it } from "vitest";
import { BASE_COLUMNS, PROVENANCE_COLUMNS, catalogRecords } from "./catalog-csv";
import { csvField } from "./dataset";

// Allocation, concurrent writers, preservation across both header versions and
// rollback/retry are exercised by integration/catalog.cjs on real PostgreSQL.
it.each([BASE_COLUMNS, BASE_COLUMNS + "," + PROVENANCE_COLUMNS])("reads supported catalog header %s", header => {
  expect(catalogRecords(header + "\n").columns).toEqual(header.split(","));
});

it("neutralizes spreadsheet formulas even when the field needs CSV quoting", () => {
  expect(csvField('=HYPERLINK("http://example.test")')).toBe(`"'=HYPERLINK(""http://example.test"")"`);
  expect(csvField("@SUM(1+1)")).toBe("'@SUM(1+1)");
});

it("rejects an unknown header before projection", () => {
  expect(() => catalogRecords("item_id,title,unknown\n")).toThrow("Unsupported catalog CSV columns");
});

it("finds all occupied IDs even in an unsorted file", () => {
  const csv = BASE_COLUMNS + "\n10,Old,doc,,,cat,,,,https://e.test/10\n3,Mid,doc,,,cat,,,,https://e.test/3\n7,Last,doc,,,cat,,,,https://e.test/7\n";
  expect([...catalogRecords(csv).records.keys()]).toEqual([10, 3, 7]);
});

it("ignores numeric physical lines inside quoted multiline fields", () => {
  const csv = BASE_COLUMNS + '\n8,Old,doc,,"year follows\n2026, a ""quoted"" note",cat,,,,\n';
  expect([...catalogRecords(csv).records.keys()]).toEqual([8]);
});

it.each(["01,A,,,,,,,,\n1,B,,,,,,,,", "2147483648,A,,,,,,,,"])("rejects invalid or duplicate identities", rows => {
  expect(() => catalogRecords(BASE_COLUMNS + "\n" + rows)).toThrow("Invalid or duplicate catalog record");
});
