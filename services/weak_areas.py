import asyncpg
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from core.dependency import get_current_user
from database.database import get_authenticated_db

CURRICULUM = [
    {
        "unit_code": "unit_1",
        "unit_title": "Unit 1: Introduction to Biology",
        "items": [
            {"code": "1.1", "title": "Definition of Biology"},
            {"code": "1.2", "title": "Why do we study Biology?"},
            {"code": "1.3", "title": "The Scientific Method"},
            {"code": "1.4", "title": "Tools of a Biologist"},
            {"code": "1.4.1", "title": "Laboratory tools of biologist"},
            {"code": "1.4.2", "title": "Field tools"},
            {"code": "1.5", "title": "The Light Microscope"},
            {"code": "1.5.1", "title": "The parts and function of the light microscope"},
            {"code": "1.5.2", "title": "Handling and using a light microscope"},
            {"code": "1.6", "title": "General Laboratory Safety Rules"},
        ],
    },
    {
        "unit_code": "unit_2",
        "unit_title": "Unit 2: Characteristics and Classification of Organisms",
        "items": [
            {"code": "2.1", "title": "Characteristics of living things"},
            {"code": "2.2", "title": "Taxonomy of living things"},
            {"code": "2.2.1", "title": "Principles of classification"},
            {"code": "2.2.2", "title": "Taxonomic hierarchies in biological classification"},
            {"code": "2.3", "title": "Relevance of classification"},
            {"code": "2.4", "title": "Linnaean system of nomenclature"},
            {"code": "2.5", "title": "Common Ethiopian animals and plants"},
            {"code": "2.6", "title": "The five-kingdom system of classification"},
            {"code": "2.6.1", "title": "Kingdom Monera"},
            {"code": "2.6.2", "title": "Kingdom Protista"},
            {"code": "2.6.3", "title": "Kingdom Fungi"},
            {"code": "2.6.4", "title": "Kingdom Plantae"},
            {"code": "2.6.5", "title": "Kingdom Animalia"},
            {"code": "2.7", "title": "Renowned Taxonomists in Ethiopia"},
        ],
    },
    {
        "unit_code": "unit_3",
        "unit_title": "Unit 3: Cells",
        "items": [
            {"code": "3.2", "title": "Cell theory"},
            {"code": "3.3", "title": "Cell structure and function"},
            {"code": "3.4", "title": "Types of cells"},
            {"code": "3.5", "title": "Animal and plant cells"},
            {"code": "3.6", "title": "Observing cells under a microscope"},
            {"code": "3.7", "title": "The cell and its environment"},
            {"code": "3.7.1", "title": "Passive transport"},
            {"code": "3.7.2", "title": "Active transport"},
            {"code": "3.8", "title": "Levels of Biological Organization"},
        ],
    },
    {
        "unit_code": "unit_4",
        "unit_title": "Unit 4: Reproduction",
        "items": [
            {"code": "4.1", "title": "Introduction to reproduction"},
            {"code": "4.2", "title": "Asexual reproduction"},
            {"code": "4.3", "title": "Types of asexual reproduction"},
            {"code": "4.3.1", "title": "Fission"},
            {"code": "4.3.2", "title": "Fragmentation"},
            {"code": "4.3.3", "title": "Budding"},
            {"code": "4.3.4", "title": "Vegetative propagation"},
            {"code": "4.4", "title": "Sexual reproduction in Humans"},
            {"code": "4.5", "title": "Primary and secondary sexual characteristics"},
            {"code": "4.6", "title": "Male reproductive structures"},
            {"code": "4.7", "title": "Female reproductive structures"},
            {"code": "4.8", "title": "The Menstrual cycle"},
            {"code": "4.9", "title": "Fertilization and pregnancy"},
            {"code": "4.10", "title": "Methods of birth control"},
            {"code": "4.11", "title": "Sexually transmitted infections (STIs): Transmission and prevention"},
        ],
    },
    {
        "unit_code": "unit_5",
        "unit_title": "Unit 5: Human Health, Nutrition, and Disease",
        "items": [
            {"code": "5.1", "title": "What is food?"},
            {"code": "5.2", "title": "Nutrition"},
            {"code": "5.3", "title": "Nutrients"},
            {"code": "5.4", "title": "Balanced diets"},
            {"code": "5.5", "title": "Deficiency diseases"},
            {"code": "5.6", "title": "Malnutrition"},
            {"code": "5.7", "title": "Substance abuse"},
            {"code": "5.8", "title": "Infectious and noninfectious diseases"},
            {"code": "5.8.1", "title": "Infectious diseases"},
            {"code": "5.8.2", "title": "Non-infectious diseases"},
            {"code": "5.9", "title": "Renowned Nutritionists in Ethiopia"},
        ],
    },
    {
        "unit_code": "unit_6",
        "unit_title": "Unit 6: Ecology",
        "items": [
            {"code": "6.1", "title": "Ecology"},
            {"code": "6.1.1", "title": "Definitions of Ecological Terms"},
            {"code": "6.1.2", "title": "Biotic and abiotic components"},
            {"code": "6.1.3", "title": "Ecological levels"},
            {"code": "6.1.4", "title": "Ecosystems"},
            {"code": "6.1.5", "title": "Biomes"},
            {"code": "6.1.6", "title": "Ecological succession"},
            {"code": "6.2", "title": "Ecological relationships"},
        ],
    },
]

class ToggleRequest(BaseModel):
    unit_code: str
    code: str
    title: str
    checked: bool


router = APIRouter(tags=["Weak areas"])


@router.get("/curriculum")
async def get_curriculum():
    return CURRICULUM


@router.get("/weak-areas")
async def get_weak_areas(
    user_id: int = Depends(get_current_user),
    db: asyncpg.Connection = Depends(get_authenticated_db),
):
    rows = await db.fetch(
        """
        SELECT unit_code, code, title
        FROM weak_areas
        WHERE user_id = $1 AND status = 'active'
        ORDER BY code
        """,
        user_id,
    )
    return {
        "active_codes": [r["code"] for r in rows],
        "items": [dict(r) for r in rows],
    }


@router.post("/weak-areas/toggle")
async def toggle_weak_area(
    req: ToggleRequest,
    user_id: int = Depends(get_current_user),
    db: asyncpg.Connection = Depends(get_authenticated_db),
):
    if req.checked:
        await db.execute(
            """
            INSERT INTO weak_areas (user_id, unit_code, code, title, status, updated_at)
            VALUES ($1, $2, $3, $4, 'active', NOW())
            ON CONFLICT (user_id, code)
            DO UPDATE SET
                unit_code = EXCLUDED.unit_code,
                title = EXCLUDED.title,
                status = 'active',
                updated_at = NOW()
            """,
            user_id,
            req.unit_code,
            req.code,
            req.title,
        )
        return {"code": req.code, "status": "active"}

    await db.execute(
        """
        UPDATE weak_areas
        SET status = 'inactive', updated_at = NOW()
        WHERE user_id = $1 AND code = $2
        """,
        user_id,
        req.code,
    )
    return {"code": req.code, "status": "inactive"}
