"""Versioned product invoices, bills, contacts, and aging API."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from ..arap_schemas import (
    AgingReportV1,
    ArApSettingsReadV1,
    ArApSettingsUpdateV1,
    BusinessDocumentCreateV1,
    BusinessDocumentLineReadV1,
    BusinessDocumentPaymentApplyV1,
    BusinessDocumentPaymentReadV1,
    BusinessDocumentReadV1,
    BusinessDocumentVoidV1,
    ContactCreateV1,
    ContactReadV1,
)
from ..db import get_session
from ..models.models import (
    AccountingModule,
    BusinessDocument,
    BusinessDocumentStatus,
    BusinessDocumentType,
    User,
)
from ..security import get_current_organization, get_current_user
from ..services.arap_service import ArApService
from ..services.workspace_module_service import require_module

router = APIRouter(prefix="/api/v1", tags=["product-v1-ar-ap"])


def _service(workspace_id: int, session: Session, current_user: User) -> tuple[ArApService, bool]:
    context = get_current_organization(
        organization_id=workspace_id,
        session=session,
        current_user=current_user,
    )
    try:
        require_module(session, context.organization, AccountingModule.AR_AP)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    can_manage = bool(context.membership.is_admin or context.membership.can_manage_ledger)
    return ArApService(session, context.organization), can_manage


def _document_read(service: ArApService, document: BusinessDocument) -> BusinessDocumentReadV1:
    if document.id is None:
        raise ValueError("Business document missing identifier")
    document_id = document.id
    contact = service.contact(document.contact_id)
    return BusinessDocumentReadV1(
        id=document_id,
        document_type=document.document_type,
        document_number=document.document_number,
        contact_id=document.contact_id,
        contact_name=contact.name,
        issue_date=document.issue_date,
        due_date=document.due_date,
        currency=document.currency,
        status=document.status,
        subtotal=Decimal(str(document.subtotal)),
        balance_due=Decimal(str(document.balance_due)),
        posted_transaction_id=document.posted_transaction_id,
        lines=[BusinessDocumentLineReadV1.model_validate(line) for line in service.lines(document_id)],
        payments=[BusinessDocumentPaymentReadV1.model_validate(payment) for payment in service.payments(document_id)],
    )


@router.get("/workspaces/{workspace_id}/ar-ap/settings", response_model=ArApSettingsReadV1 | None)
def get_ar_ap_settings(
    workspace_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ArApSettingsReadV1 | None:
    service, _can_manage = _service(workspace_id, session, current_user)
    settings = service.settings()
    return ArApSettingsReadV1.model_validate(settings) if settings is not None else None


@router.put("/workspaces/{workspace_id}/ar-ap/settings", response_model=ArApSettingsReadV1)
def update_ar_ap_settings(
    workspace_id: int,
    payload: ArApSettingsUpdateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ArApSettingsReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="AR/AP settings require ledger access")
    try:
        settings = service.update_settings(
            receivable_account_id=payload.receivable_account_id,
            payable_account_id=payload.payable_account_id,
            default_cash_account_id=payload.default_cash_account_id,
            updated_by_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ArApSettingsReadV1.model_validate(settings)


@router.get("/workspaces/{workspace_id}/contacts", response_model=list[ContactReadV1])
def list_contacts(
    workspace_id: int,
    include_inactive: bool = False,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[ContactReadV1]:
    service, _can_manage = _service(workspace_id, session, current_user)
    return [ContactReadV1.model_validate(contact) for contact in service.contacts(include_inactive=include_inactive)]


@router.post("/workspaces/{workspace_id}/contacts", response_model=ContactReadV1, status_code=201)
def create_contact(
    workspace_id: int,
    payload: ContactCreateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ContactReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Contact changes require ledger access")
    contact = service.create_contact(name=payload.name, role=payload.role, email=payload.email)
    return ContactReadV1.model_validate(contact)


@router.get("/workspaces/{workspace_id}/documents", response_model=list[BusinessDocumentReadV1])
def list_documents(
    workspace_id: int,
    document_type: BusinessDocumentType | None = None,
    status: BusinessDocumentStatus | None = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[BusinessDocumentReadV1]:
    service, _can_manage = _service(workspace_id, session, current_user)
    return [
        _document_read(service, document) for document in service.documents(document_type=document_type, status=status)
    ]


@router.post("/workspaces/{workspace_id}/documents", response_model=BusinessDocumentReadV1, status_code=201)
def create_document(
    workspace_id: int,
    payload: BusinessDocumentCreateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BusinessDocumentReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Document changes require ledger access")
    try:
        document = service.create_document(payload, created_by_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _document_read(service, document)


@router.get("/workspaces/{workspace_id}/documents/{document_id}", response_model=BusinessDocumentReadV1)
def get_document(
    workspace_id: int,
    document_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BusinessDocumentReadV1:
    service, _can_manage = _service(workspace_id, session, current_user)
    try:
        return _document_read(service, service.require_document(document_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/workspaces/{workspace_id}/documents/{document_id}/post", response_model=BusinessDocumentReadV1)
def post_document(
    workspace_id: int,
    document_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BusinessDocumentReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Posting documents requires ledger access")
    try:
        document = service.post_document(document_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _document_read(service, document)


@router.post(
    "/workspaces/{workspace_id}/documents/{document_id}/payments",
    response_model=BusinessDocumentPaymentReadV1,
    status_code=201,
)
def apply_payment(
    workspace_id: int,
    document_id: int,
    payload: BusinessDocumentPaymentApplyV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BusinessDocumentPaymentReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Applying payments requires ledger access")
    try:
        payment = service.apply_payment(
            document_id,
            payment_date=payload.date,
            amount=payload.amount,
            source_reference=payload.source_reference,
            cash_account_id=payload.cash_account_id,
            applied_by_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return BusinessDocumentPaymentReadV1.model_validate(payment)


@router.post("/workspaces/{workspace_id}/documents/{document_id}/void", response_model=BusinessDocumentReadV1)
def void_document(
    workspace_id: int,
    document_id: int,
    payload: BusinessDocumentVoidV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BusinessDocumentReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Voiding documents requires ledger access")
    try:
        document = service.void_document(document_id, void_date=payload.date)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _document_read(service, document)


@router.get("/workspaces/{workspace_id}/aging", response_model=AgingReportV1)
def aging_report(
    workspace_id: int,
    document_type: BusinessDocumentType,
    as_of: date | None = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> AgingReportV1:
    service, _can_manage = _service(workspace_id, session, current_user)
    return service.aging(document_type, as_of=as_of or date.today())
