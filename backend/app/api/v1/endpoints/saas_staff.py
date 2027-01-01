from typing import List, Optional
import re
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, EmailStr, ConfigDict, field_validator
from app.application.services.staff_invitation_service import (
    StaffInvitationConflictError,
    StaffInvitationService,
    is_invitation_pending,
)
from app.domain.models.user import User, UserRole
from app.infrastructure.auth import get_current_active_user, get_password_hash, require_roles
from app.infrastructure.usernames import username_taken
from datetime import datetime

router = APIRouter()

class SaasStaffCreate(BaseModel):
    username: str
    email: EmailStr
    password: str = Field(
        ...,
        min_length=8,
        description="Password must be at least 8 characters long, contain at least one uppercase letter, one lowercase letter, one number, and one special character."
    )
    full_name: str

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not re.search(r"[A-Z]", v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not re.search(r"[a-z]", v):
            raise ValueError("Password must contain at least one lowercase letter")
        if not re.search(r"\d", v):
            raise ValueError("Password must contain at least one number")
        if not re.search(r"[@$!%*?&#]", v):
            raise ValueError("Password must contain at least one special character (@$!%*?&#)")
        return v

class SaasStaffResponse(BaseModel):
    id: str = Field(alias="_id")
    username: str
    email: Optional[EmailStr] = None
    full_name: Optional[str] = None
    role: UserRole
    is_active: bool = True
    invitation_pending: bool = False
    created_at: Optional[datetime] = None

    model_config = ConfigDict(populate_by_name=True)

def format_saas_staff(user: User) -> dict:
    return {
        "_id": str(user.id),
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "invitation_pending": is_invitation_pending(user),
        "created_at": user.created_at
    }

@router.get("/", response_model=List[SaasStaffResponse])
async def list_saas_staff(
    current_user: User = Depends(require_roles([UserRole.SUPERADMIN]))
):
    """
    List all SUPERADMIN_STAFF users. Only the primary SUPERADMIN can access this.
    """
    staff = await User.find(
        {"role": UserRole.SUPERADMIN_STAFF, "is_active": {"$ne": False}}
    ).to_list()
    return [format_saas_staff(u) for u in staff]

@router.post("/", response_model=SaasStaffResponse, status_code=status.HTTP_201_CREATED)
async def create_saas_staff(
    staff_in: SaasStaffCreate,
    current_user: User = Depends(require_roles([UserRole.SUPERADMIN]))
):
    """
    Create a new SUPERADMIN_STAFF user.
    """
    # Check if username or email already exists
    if await username_taken(staff_in.username) or await username_taken(staff_in.email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User with this username or email already exists."
        )

    new_staff = User(
        username=staff_in.username,
        email=staff_in.email,
        full_name=staff_in.full_name,
        hashed_password=get_password_hash(staff_in.password),
        role=UserRole.SUPERADMIN_STAFF,
        tenant_id=None,
        sucursal_id=None
    )
    await new_staff.insert()
    return format_saas_staff(new_staff)

class SaasStaffInvite(BaseModel):
    email: EmailStr
    full_name: Optional[str] = Field(default=None, max_length=120)


class SaasStaffInviteResponse(BaseModel):
    staff: SaasStaffResponse
    email_sent: bool
    message: str


@router.post("/invite", response_model=SaasStaffInviteResponse)
async def invite_saas_staff(
    data: SaasStaffInvite,
    request: Request,
    current_user: User = Depends(require_roles([UserRole.SUPERADMIN]))
):
    """
    Invita por correo a un colaborador SaaS: él verifica su correo y crea su contraseña.
    Repetir la llamada con un correo pendiente reenvía la invitación.
    """
    try:
        user, email_sent = await StaffInvitationService.invite(
            email=data.email,
            full_name=data.full_name,
            ip_address=request.client.host if request.client else None,
        )
    except StaffInvitationConflictError as err:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(err)) from err

    return {
        "staff": format_saas_staff(user),
        "email_sent": email_sent,
        "message": (
            f"Invitación enviada a {user.email}."
            if email_sent
            else f"La cuenta quedó pendiente, pero no se pudo enviar el correo a {user.email}. "
            "Revisa la configuración de correo del servidor y reenvía la invitación."
        ),
    }


class SaasStaffUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[EmailStr] = None
    password: Optional[str] = None

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return v
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters long")
        if not re.search(r"[A-Z]", v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not re.search(r"[a-z]", v):
            raise ValueError("Password must contain at least one lowercase letter")
        if not re.search(r"\d", v):
            raise ValueError("Password must contain at least one number")
        if not re.search(r"[@$!%*?&#]", v):
            raise ValueError("Password must contain at least one special character (@$!%*?&#)")
        return v

@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_saas_staff(
    user_id: str,
    current_user: User = Depends(require_roles([UserRole.SUPERADMIN]))
):
    """
    Delete a SUPERADMIN_STAFF user.
    """
    from bson import ObjectId
    if not ObjectId.is_valid(user_id):
        raise HTTPException(status_code=400, detail="Invalid User ID")
        
    staff = await User.get(ObjectId(user_id))
    if not staff or staff.role != UserRole.SUPERADMIN_STAFF:
        raise HTTPException(status_code=404, detail="SaaS Staff user not found")

    await staff.soft_delete()

@router.put("/{user_id}", response_model=SaasStaffResponse)
async def update_saas_staff(
    user_id: str,
    staff_in: SaasStaffUpdate,
    current_user: User = Depends(require_roles([UserRole.SUPERADMIN]))
):
    """
    Update a SUPERADMIN_STAFF user's full_name, email, or password.
    """
    from bson import ObjectId
    if not ObjectId.is_valid(user_id):
        raise HTTPException(status_code=400, detail="Invalid User ID")

    staff = await User.get(ObjectId(user_id))
    if not staff or staff.role != UserRole.SUPERADMIN_STAFF:
        raise HTTPException(status_code=404, detail="SaaS Staff user not found")

    if staff_in.full_name is not None:
        staff.full_name = staff_in.full_name
    if staff_in.email is not None:
        if await username_taken(staff_in.email, exclude_id=staff.id):
            raise HTTPException(status_code=400, detail="Este correo ya está en uso por otra cuenta.")
        staff.email = staff_in.email
    if staff_in.password:
        staff.hashed_password = get_password_hash(staff_in.password)

    await staff.save()
    return format_saas_staff(staff)
