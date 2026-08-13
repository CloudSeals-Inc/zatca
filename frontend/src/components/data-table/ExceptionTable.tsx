import {
  type ColumnDef,
  type ColumnFiltersState,
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  type SortingState,
  useReactTable,
  type VisibilityState,
} from "@tanstack/react-table";
import { ChevronDown, ChevronLeft, ChevronRight, Columns3, Search, SlidersHorizontal } from "lucide-react";
import { useMemo, useState } from "react";
import { CATEGORY_META, PRIORITY_WEIGHT } from "../../lib/meta";
import { formatDeadline, formatSar } from "../../lib/format";
import type { ReconciliationException } from "../../types/api";
import { PriorityBadge, cn } from "../ui";

type ExceptionTableProps = {
  rows: ReconciliationException[];
  onSelect: (row: ReconciliationException) => void;
  compact?: boolean;
  initialProperty?: string;
};

export function ExceptionTable({ rows, onSelect, compact = false, initialProperty = "" }: ExceptionTableProps) {
  const [sorting, setSorting] = useState<SortingState>([]);
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>(initialProperty ? [{ id: "property_code", value: initialProperty }] : []);
  const [globalFilter, setGlobalFilter] = useState("");
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>(compact ? { vat_sar: false, owner: false } : {});
  const [columnsOpen, setColumnsOpen] = useState(false);

  const columns = useMemo<ColumnDef<ReconciliationException>[]>(() => [
    {
      accessorKey: "priority",
      header: "Priority",
      sortingFn: (a, b) => PRIORITY_WEIGHT[a.original.priority] - PRIORITY_WEIGHT[b.original.priority],
      cell: ({ row }) => <PriorityBadge priority={row.original.priority} />,
    },
    { accessorKey: "invoice_number", header: "Invoice", cell: ({ row }) => <span className="font-mono table-id">{row.original.invoice_number ?? "Unattributed"}</span> },
    { accessorKey: "property_code", header: "Property", cell: ({ row }) => row.original.property_code ?? "Unattributed" },
    { accessorKey: "category", header: "Cause", cell: ({ row }) => CATEGORY_META[row.original.category].label },
    { accessorKey: "value_sar", header: "Net SAR", cell: ({ getValue }) => <span className="tabular table-money">{formatSar(String(getValue()))}</span>, sortingFn: (a, b) => Number(a.original.value_sar) - Number(b.original.value_sar) },
    { accessorKey: "vat_sar", header: "VAT SAR", cell: ({ getValue }) => <span className="tabular table-money">{formatSar(String(getValue()))}</span> },
    { accessorKey: "owner", header: "Owner" },
    { accessorKey: "days_remaining", header: "Deadline", cell: ({ row }) => <span className={cn("deadline", row.original.days_remaining !== null && row.original.days_remaining < 0 && "deadline--overdue")}>{formatDeadline(row.original.days_remaining)}</span> },
  ], []);

  const table = useReactTable({
    data: rows,
    columns,
    state: { sorting, columnFilters, globalFilter, columnVisibility },
    onSortingChange: setSorting,
    onColumnFiltersChange: setColumnFilters,
    onGlobalFilterChange: setGlobalFilter,
    onColumnVisibilityChange: setColumnVisibility,
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize: compact ? 8 : 25 } },
  });

  const priorities = ["", "critical", "high", "medium", "low"];
  const categories = ["", ...Object.keys(CATEGORY_META)];
  const owners = ["", ...new Set(rows.map((row) => row.owner))];
  const properties = ["", ...new Set(rows.map((row) => row.property_code ?? "unattributed"))];

  return (
    <div className="data-grid">
      {!compact && (
        <div className="data-grid__toolbar">
          <label className="search-field"><Search size={16} /><span className="sr-only">Search exceptions</span><input value={globalFilter} onChange={(event) => setGlobalFilter(event.target.value)} placeholder="Search invoice, property or owner" /></label>
          <div className="data-grid__filters">
            <FilterSelect label="Priority" values={priorities} value={filterValue(table.getColumn("priority")?.getFilterValue())} onChange={(value) => table.getColumn("priority")?.setFilterValue(value || undefined)} />
            <FilterSelect label="Cause" values={categories} value={filterValue(table.getColumn("category")?.getFilterValue())} onChange={(value) => table.getColumn("category")?.setFilterValue(value || undefined)} />
            <FilterSelect label="Owner" values={owners} value={filterValue(table.getColumn("owner")?.getFilterValue())} onChange={(value) => table.getColumn("owner")?.setFilterValue(value || undefined)} />
            <FilterSelect label="Property" values={properties} value={filterValue(table.getColumn("property_code")?.getFilterValue())} onChange={(value) => table.getColumn("property_code")?.setFilterValue(value || undefined)} />
            <div className="column-picker">
              <button type="button" onClick={() => setColumnsOpen((value) => !value)}><Columns3 size={16} /> Columns <ChevronDown size={14} /></button>
              {columnsOpen && <div className="column-picker__menu">{table.getAllLeafColumns().map((column) => <label key={column.id}><input type="checkbox" checked={column.getIsVisible()} onChange={column.getToggleVisibilityHandler()} /> {typeof column.columnDef.header === "string" ? column.columnDef.header : column.id}</label>)}</div>}
            </div>
          </div>
        </div>
      )}
      {compact && <div className="data-grid__compact-label"><SlidersHorizontal size={15} /> Highest-priority loaded exceptions</div>}
      <div className="data-grid__scroll">
        <table>
          <caption className="sr-only">Exceptions ranked by priority and monetary value</caption>
          <thead>{table.getHeaderGroups().map((group) => <tr key={group.id}>{group.headers.map((header) => <th key={header.id}><button type="button" disabled={!header.column.getCanSort()} onClick={header.column.getToggleSortingHandler()}>{flexRender(header.column.columnDef.header, header.getContext())}{header.column.getIsSorted() && <ChevronDown size={13} className={header.column.getIsSorted() === "asc" ? "rotate-180" : ""} />}</button></th>)}</tr>)}</thead>
          <tbody>{table.getRowModel().rows.map((row) => <tr key={row.id} tabIndex={0} onClick={() => onSelect(row.original)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") onSelect(row.original); }}>{row.getVisibleCells().map((cell) => <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>)}</tr>)}</tbody>
        </table>
      </div>
      {!compact && (
        <div className="data-grid__footer">
          <p>Showing {table.getRowModel().rows.length} of {table.getFilteredRowModel().rows.length} loaded rows</p>
          <div><span>Page {table.getState().pagination.pageIndex + 1} of {Math.max(table.getPageCount(), 1)}</span><button type="button" aria-label="Previous page" onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}><ChevronLeft size={17} /></button><button type="button" aria-label="Next page" onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}><ChevronRight size={17} /></button></div>
        </div>
      )}
    </div>
  );
}

function FilterSelect({ label, values, value, onChange }: { label: string; values: string[]; value: string; onChange: (value: string) => void }) {
  return <label className="filter-select"><span className="sr-only">{label}</span><select value={value} onChange={(event) => onChange(event.target.value)}><option value="">All {label.toLowerCase()}</option>{values.filter(Boolean).map((item) => <option key={item} value={item}>{CATEGORY_META[item as keyof typeof CATEGORY_META]?.label ?? item}</option>)}</select><ChevronDown size={13} /></label>;
}

function filterValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}
