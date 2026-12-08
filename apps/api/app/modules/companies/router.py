import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.core.errors import problem_responses
from app.core.query import InvalidCursorError
from app.modules.companies import service
from app.modules.companies.repo import CompanyFilters, CompanyRepo
from app.modules.companies.schemas import (
    CompanyCreate,
    CompanyDetail,
    CompanyPage,
    CompanySort,
    ContactCreate,
    ContactOut,
    ContactPage,
    ContactUpdate,
    UserCompanyOut,
    UserCompanyUpdate,
)
from app.modules.identity.deps import CurrentAuth

companies_router = APIRouter(
    prefix="/api/v1/companies", tags=["companies"], responses=problem_responses(401)
)
contacts_router = APIRouter(
    prefix="/api/v1/contacts", tags=["contacts"], responses=problem_responses(401)
)


def get_company_repo(auth: CurrentAuth) -> CompanyRepo:
    """The only way to obtain a CompanyRepo: bound to the authenticated user."""
    return CompanyRepo(auth.db, auth.user.id)


Repo = Annotated[CompanyRepo, Depends(get_company_repo)]
Cursor = Annotated[str | None, Query(max_length=64)]
Limit = Annotated[int, Query(ge=1, le=100)]
Filter = Annotated[str | None, Query(min_length=1, max_length=200)]

_COMPANY_404 = HTTPException(status_code=404, detail="Company not found.")
_CONTACT_404 = HTTPException(status_code=404, detail="Contact not found.")


@companies_router.get(
    "", operation_id="list_companies", responses=problem_responses(422)
)
def list_companies(
    repo: Repo,
    q: Filter = None,
    is_startup: bool | None = None,
    city: Filter = None,
    sector: Filter = None,
    has_open_roles: bool | None = None,
    watching: bool | None = None,
    sort: CompanySort = "name",
    cursor: Cursor = None,
    limit: Limit = 50,
) -> CompanyPage:
    """Shared catalog companies plus the user's private entries."""
    filters = CompanyFilters(
        q=q,
        is_startup=is_startup,
        city=city,
        sector=sector,
        has_open_roles=has_open_roles,
        watching=watching,
        sort=sort,
    )
    try:
        return service.list_companies(repo, filters, cursor=cursor, limit=limit)
    except InvalidCursorError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@companies_router.post(
    "",
    operation_id="create_company",
    status_code=201,
    responses=problem_responses(422),
)
def create_company(body: CompanyCreate, repo: Repo) -> CompanyDetail:
    """Create a private company entry (visible only to the current user)."""
    return service.create_private_company(repo, body)


@companies_router.get(
    "/{company_id}", operation_id="get_company", responses=problem_responses(404)
)
def get_company(company_id: uuid.UUID, repo: Repo) -> CompanyDetail:
    """Company detail with its open jobs count and the user's private contacts."""
    try:
        return service.get_company(repo, company_id)
    except service.CompanyNotFoundError as exc:
        raise _COMPANY_404 from exc


@companies_router.patch(
    "/{company_id}/user-state",
    operation_id="update_company_user_state",
    responses=problem_responses(404, 422),
)
def update_user_state(
    company_id: uuid.UUID, body: UserCompanyUpdate, repo: Repo
) -> UserCompanyOut:
    """Watch/unwatch a company and keep private notes about it."""
    try:
        return service.update_user_company(repo, company_id, body)
    except service.CompanyNotFoundError as exc:
        raise _COMPANY_404 from exc


@contacts_router.get("", operation_id="list_contacts", responses=problem_responses(422))
def list_contacts(
    repo: Repo,
    company_id: uuid.UUID | None = None,
    cursor: Cursor = None,
    limit: Limit = 50,
) -> ContactPage:
    try:
        return service.list_contacts(
            repo, company_id=company_id, cursor=cursor, limit=limit
        )
    except InvalidCursorError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@contacts_router.post(
    "",
    operation_id="create_contact",
    status_code=201,
    responses=problem_responses(404, 409, 422),
)
def create_contact(body: ContactCreate, repo: Repo) -> ContactOut:
    try:
        return service.create_contact(repo, body)
    except service.CompanyNotFoundError as exc:
        raise _COMPANY_404 from exc
    except service.ContactConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@contacts_router.get(
    "/{contact_id}", operation_id="get_contact", responses=problem_responses(404)
)
def get_contact(contact_id: uuid.UUID, repo: Repo) -> ContactOut:
    try:
        return service.get_contact(repo, contact_id)
    except service.ContactNotFoundError as exc:
        raise _CONTACT_404 from exc


@contacts_router.patch(
    "/{contact_id}",
    operation_id="update_contact",
    responses=problem_responses(404, 409, 422),
)
def update_contact(
    contact_id: uuid.UUID, body: ContactUpdate, repo: Repo
) -> ContactOut:
    try:
        return service.update_contact(repo, contact_id, body)
    except service.ContactNotFoundError as exc:
        raise _CONTACT_404 from exc
    except service.ContactConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@contacts_router.delete(
    "/{contact_id}",
    operation_id="delete_contact",
    status_code=204,
    responses=problem_responses(404),
)
def delete_contact(contact_id: uuid.UUID, repo: Repo) -> Response:
    try:
        service.delete_contact(repo, contact_id)
    except service.ContactNotFoundError as exc:
        raise _CONTACT_404 from exc
    return Response(status_code=204)
