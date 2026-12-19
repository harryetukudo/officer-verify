"""Bulk enrolment from a CSV file.

Each valid row becomes one "Create officer" change request, tagged with a batch id, so a
second person still approves every officer. Nothing is saved unless the WHOLE file is valid.

Columns (header row required, any order, case ignored):
  service_number  required
  full_name       required
  rank            required
  station_code    required; must match a station already in the register
  card_expires    optional; YYYY-MM-DD or DD/MM/YYYY
  status          optional; active (default), suspended, dismissed, retired, deceased
  sensitive       optional; yes/no. Yes = never confirmed through public channels

Any other column is refused, so data the register must not hold (home addresses,
personal phone numbers, next of kin...) cannot slip in through a spreadsheet.
"""
import csv
import hashlib
import io
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime

from django.db import transaction
from django.utils import timezone

from audit.models import record

from . import services
from .models import ChangeRequest, Officer, Station, normalise_service_number

COLUMNS = ["service_number", "full_name", "rank", "station_code", "card_expires", "status", "sensitive"]
REQUIRED = ["service_number", "full_name", "rank", "station_code"]
ALIASES = {"station": "station_code", "service_no": "service_number", "name": "full_name",
           "is_sensitive": "sensitive", "card_expiry": "card_expires", "expires": "card_expires"}
MAX_ROWS = 2000
MAX_BYTES = 2 * 1024 * 1024
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"]
YES = {"yes", "y", "true", "1"}
NO = {"no", "n", "false", "0", ""}
FORMULA_START = ("=", "+", "-", "@")
# Nigeria Police Force ranks, for a spelling check (a warning only: titles vary in practice).
KNOWN_RANKS = {r.lower() for r in [
    "Constable", "Police Constable", "Corporal", "Sergeant", "Sergeant Major", "Inspector",
    "Assistant Superintendent of Police", "ASP", "Deputy Superintendent of Police", "DSP",
    "Superintendent of Police", "SP", "Chief Superintendent of Police", "CSP",
    "Assistant Commissioner of Police", "ACP", "Deputy Commissioner of Police", "DCP",
    "Commissioner of Police", "CP", "Assistant Inspector-General of Police", "AIG",
    "Deputy Inspector-General of Police", "DIG", "Inspector-General of Police", "IGP"]}


@dataclass
class Row:
    line: int
    raw: dict
    changes: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


@dataclass
class ImportResult:
    rows: list = field(default_factory=list)
    file_errors: list = field(default_factory=list)
    sha256: str = ""

    @property
    def ok(self):
        return not self.file_errors and self.rows and not any(r.errors for r in self.rows)

    @property
    def error_count(self):
        return len(self.file_errors) + sum(1 for r in self.rows if r.errors)


def template_csv() -> str:
    return ("service_number,full_name,rank,station_code,card_expires,status,sensitive\n"
            "AB12345,Firstname Surname,Inspector,STN-01,2027-12-31,active,no\n")


def _header(name: str) -> str:
    key = (name or "").strip().lower().replace(" ", "_").replace("-", "_").replace(".", "")
    return ALIASES.get(key, key)


def _parse_date(value: str):
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def parse(data: bytes) -> ImportResult:
    """Read and check a CSV file. Saves nothing."""
    result = ImportResult(sha256=hashlib.sha256(data).hexdigest())
    if len(data) > MAX_BYTES:
        result.file_errors.append(f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB. Split it into smaller files.")
        return result
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        result.file_errors.append("The file is not UTF-8 text. In Excel use Save As > 'CSV UTF-8'.")
        return result
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        result.file_errors.append("The file is empty.")
        return result
    except csv.Error as e:
        result.file_errors.append(f"Could not read the file as CSV: {e}")
        return result
    names = [_header(h) for h in header]
    unknown = [h for h, n in zip(header, names) if n and n not in COLUMNS]
    if unknown:
        result.file_errors.append(
            f"Unknown column(s): {', '.join(unknown)}. Allowed: {', '.join(COLUMNS)}. "
            "Remove other columns: the register must not hold addresses, personal phone numbers or family details.")
    missing = [c for c in REQUIRED if c not in names]
    if missing:
        result.file_errors.append(f"Missing required column(s): {', '.join(missing)}.")
    dupes = sorted({n for n in names if n and names.count(n) > 1})
    if dupes:
        result.file_errors.append(f"Column(s) appear more than once: {', '.join(dupes)}.")
    if result.file_errors:
        return result
    try:
        for values in reader:
            if not any(v.strip() for v in values):
                continue  # blank line
            if len(result.rows) >= MAX_ROWS:
                result.file_errors.append(f"More than {MAX_ROWS} officers. Split the file into smaller files.")
                return result
            raw = {n: (values[i].strip() if i < len(values) else "") for i, n in enumerate(names) if n}
            if len(values) > len(names) and any(v.strip() for v in values[len(names):]):
                row = Row(reader.line_num, raw, errors=["More values than columns."])
            else:
                row = Row(reader.line_num, raw)
            result.rows.append(row)
    except csv.Error as e:
        result.file_errors.append(f"Line {reader.line_num}: could not read the CSV ({e}).")
        return result
    if not result.rows:
        result.file_errors.append("No officers found under the header row.")
        return result
    validate(result.rows)
    return result


def _check_row(row: Row, stations: set, today: date):
    raw, ch = row.raw, row.changes
    for col in REQUIRED:
        if not raw.get(col):
            row.errors.append(f"{col} is empty")
    for col, value in raw.items():
        if value.startswith(FORMULA_START) and col != "card_expires":
            row.errors.append(f"{col} starts with '{value[0]}', which looks like a spreadsheet formula")

    sn = normalise_service_number(raw.get("service_number", ""))
    if raw.get("service_number"):
        if not 3 <= len(sn) <= 32:
            row.errors.append("service_number must be 3 to 32 letters or digits")
        ch["service_number"] = sn
    if raw.get("full_name"):
        if len(raw["full_name"]) > 200:
            row.errors.append("full_name is longer than 200 characters")
        ch["full_name"] = " ".join(raw["full_name"].split())
    if raw.get("rank"):
        if len(raw["rank"]) > 64:
            row.errors.append("rank is longer than 64 characters")
        ch["rank"] = " ".join(raw["rank"].split())
        if ch["rank"].lower() not in KNOWN_RANKS:
            row.warnings.append(f"rank {ch['rank']!r} is not a standard police rank: check the spelling")
    code = raw.get("station_code", "").upper()
    if code:
        if code not in stations:
            row.errors.append(f"station_code {raw['station_code']!r} is not in the register (add the station first)")
        ch["station"] = code

    expires = raw.get("card_expires", "")
    if expires:
        d = _parse_date(expires)
        if d is None:
            row.errors.append(f"card_expires {expires!r} is not a date (use YYYY-MM-DD or DD/MM/YYYY)")
        else:
            ch["card_expires"] = d.isoformat()
            if d < today:
                row.warnings.append("card has already expired: the public will be told the card is not valid")
    else:
        row.warnings.append("no card_expires: the public will be told the card is not valid")

    status = raw.get("status", "").lower()
    if status:
        if status not in Officer.Status.values:
            row.errors.append(f"status {raw['status']!r} must be one of {', '.join(Officer.Status.values)}")
        elif status != Officer.Status.ACTIVE:
            ch["status"] = status
    sensitive = raw.get("sensitive", "").lower()
    if sensitive in YES:
        ch["is_sensitive"] = True
    elif sensitive not in NO:
        row.errors.append(f"sensitive {raw['sensitive']!r} must be yes or no")


def validate(rows: list):
    """Check every row against the file itself and the current register."""
    stations = set(Station.objects.values_list("code", flat=True))
    today = timezone.localdate()
    for row in rows:
        _check_row(row, stations, today)

    numbers = [r.changes.get("service_number") for r in rows if r.changes.get("service_number")]
    first_line = {}
    for r in rows:
        sn = r.changes.get("service_number")
        if not sn:
            continue
        if sn in first_line:
            r.errors.append(f"service number {sn} is also on line {first_line[sn]}")
        else:
            first_line[sn] = r.line
    existing = set(Officer.objects.filter(service_number__in=numbers).values_list("service_number", flat=True))
    pending = {cr.changes.get("service_number") for cr in ChangeRequest.objects.filter(
        kind=ChangeRequest.Kind.CREATE, state=ChangeRequest.State.PENDING)}
    for r in rows:
        sn = r.changes.get("service_number")
        if sn in existing:
            r.errors.append(f"{sn} is already in the register (change it with an update request instead)")
        elif sn in pending:
            r.errors.append(f"{sn} already has a pending 'Create officer' request")


def new_batch_id() -> str:
    return f"IMP-{timezone.localdate():%Y%m%d}-{secrets.token_hex(2).upper()}"


@transaction.atomic
def commit(user, rows: list, filename: str, sha256: str) -> tuple[str, int]:
    """Re-check the rows (the register may have changed) and create one request per officer."""
    fresh = [Row(r.line, r.raw) for r in rows]
    validate(fresh)
    bad = [r for r in fresh if r.errors]
    if bad:
        raise ValueError(f"{len(bad)} row(s) are no longer valid, starting with line {bad[0].line}: "
                         f"{bad[0].errors[0]}. Upload the file again to see all problems.")
    batch = new_batch_id()
    reason = f"Bulk import {batch} from {filename[:100]}"
    for r in fresh:
        services.propose(user, ChangeRequest.Kind.CREATE, reason, changes=r.changes, batch=batch)
    record(user, "import.submitted", None, object_type="registry.ImportBatch", object_id=batch, data={"batch": batch, "file": filename[:200], "sha256": sha256,
                                           "officers": len(fresh)})
    return batch, len(fresh)
