from fastapi import APIRouter, Depends

from marksapp.web.security import require_owner

router = APIRouter(dependencies=[Depends(require_owner)])
