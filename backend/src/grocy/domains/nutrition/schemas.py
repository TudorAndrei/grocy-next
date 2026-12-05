from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator


class BasisUnit(StrEnum):
    G = "g"
    ML = "ml"
    SERVING = "serving"


class SourceType(StrEnum):
    PACKAGING_LABEL = "packaging_label"
    MANUAL = "manual"
    EXTERNAL_DATABASE = "external_database"


class ProposalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CONFLICT = "conflict"


CORE_NUTRIENT_FIELDS = (
    "energy_kj",
    "energy_kcal",
    "protein_g",
    "carbohydrates_g",
    "sugars_g",
    "fat_g",
    "saturated_fat_g",
    "fiber_g",
    "salt_g",
)

# Optional label items and the EU 1169/2011 Annex XIII vitamins and minerals.
EXTENDED_NUTRIENT_FIELDS = (
    "monounsaturated_fat_g",
    "polyunsaturated_fat_g",
    "trans_fat_g",
    "cholesterol_mg",
    "sodium_mg",
    "polyols_g",
    "starch_g",
    "added_sugars_g",
    "vitamin_a_ug",
    "vitamin_d_ug",
    "vitamin_e_mg",
    "vitamin_k_ug",
    "vitamin_c_mg",
    "thiamin_mg",
    "riboflavin_mg",
    "niacin_mg",
    "vitamin_b6_mg",
    "folate_ug",
    "vitamin_b12_ug",
    "biotin_ug",
    "pantothenic_acid_mg",
    "potassium_mg",
    "chloride_mg",
    "calcium_mg",
    "phosphorus_mg",
    "magnesium_mg",
    "iron_mg",
    "zinc_mg",
    "copper_mg",
    "manganese_mg",
    "fluoride_mg",
    "selenium_ug",
    "chromium_ug",
    "molybdenum_ug",
    "iodine_ug",
)

NUTRIENT_FIELDS = CORE_NUTRIENT_FIELDS + EXTENDED_NUTRIENT_FIELDS


class Allergen(StrEnum):
    GLUTEN = "gluten"
    CRUSTACEANS = "crustaceans"
    EGGS = "eggs"
    FISH = "fish"
    PEANUTS = "peanuts"
    SOYBEANS = "soybeans"
    MILK = "milk"
    NUTS = "nuts"
    CELERY = "celery"
    MUSTARD = "mustard"
    SESAME = "sesame"
    SULPHITES = "sulphites"
    LUPIN = "lupin"
    MOLLUSCS = "molluscs"


class AllergenStatus(StrEnum):
    CONTAINS = "contains"
    MAY_CONTAIN = "may_contain"
    FREE = "free"


def drop_unknown_allergens(value: Any) -> Any:
    """An allergen with no status is unknown, so a null value is the same as an absent key."""
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if v is not None}
    return value


Allergens = Annotated[
    dict[Allergen, AllergenStatus],
    BeforeValidator(drop_unknown_allergens),
]


class NutritionBasis(BaseModel):
    quantity: Decimal = Field(gt=0)
    unit: BasisUnit


class NutritionSource(BaseModel):
    type: SourceType = SourceType.PACKAGING_LABEL
    barcode: str | None = None
    note: str | None = None
    photo_path: str | None = None
    external_url: str | None = None


class Nutrients(BaseModel):
    model_config = ConfigDict(extra="forbid")

    energy_kj: Decimal | None = None
    energy_kcal: Decimal | None = None
    protein_g: Decimal | None = None
    carbohydrates_g: Decimal | None = None
    sugars_g: Decimal | None = None
    fat_g: Decimal | None = None
    saturated_fat_g: Decimal | None = None
    fiber_g: Decimal | None = None
    salt_g: Decimal | None = None
    monounsaturated_fat_g: Decimal | None = None
    polyunsaturated_fat_g: Decimal | None = None
    trans_fat_g: Decimal | None = None
    cholesterol_mg: Decimal | None = None
    sodium_mg: Decimal | None = None
    polyols_g: Decimal | None = None
    starch_g: Decimal | None = None
    added_sugars_g: Decimal | None = None
    vitamin_a_ug: Decimal | None = None
    vitamin_d_ug: Decimal | None = None
    vitamin_e_mg: Decimal | None = None
    vitamin_k_ug: Decimal | None = None
    vitamin_c_mg: Decimal | None = None
    thiamin_mg: Decimal | None = None
    riboflavin_mg: Decimal | None = None
    niacin_mg: Decimal | None = None
    vitamin_b6_mg: Decimal | None = None
    folate_ug: Decimal | None = None
    vitamin_b12_ug: Decimal | None = None
    biotin_ug: Decimal | None = None
    pantothenic_acid_mg: Decimal | None = None
    potassium_mg: Decimal | None = None
    chloride_mg: Decimal | None = None
    calcium_mg: Decimal | None = None
    phosphorus_mg: Decimal | None = None
    magnesium_mg: Decimal | None = None
    iron_mg: Decimal | None = None
    zinc_mg: Decimal | None = None
    copper_mg: Decimal | None = None
    manganese_mg: Decimal | None = None
    fluoride_mg: Decimal | None = None
    selenium_ug: Decimal | None = None
    chromium_ug: Decimal | None = None
    molybdenum_ug: Decimal | None = None
    iodine_ug: Decimal | None = None

    @field_validator("*", mode="before")
    @classmethod
    def reject_bool(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("boolean is not a valid nutrient value")
        return value

    @field_validator(*NUTRIENT_FIELDS)
    @classmethod
    def non_negative(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and value < 0:
            raise ValueError("nutrient values must be non-negative")
        return value

    @model_validator(mode="after")
    def check_relationships(self) -> "Nutrients":
        if (
            self.sugars_g is not None
            and self.carbohydrates_g is not None
            and self.sugars_g > self.carbohydrates_g
        ):
            raise ValueError("sugars_g cannot exceed carbohydrates_g on the same basis")
        if (
            self.saturated_fat_g is not None
            and self.fat_g is not None
            and self.saturated_fat_g > self.fat_g
        ):
            raise ValueError("saturated_fat_g cannot exceed fat_g on the same basis")
        return self

    def as_dict(self) -> dict[str, Decimal | None]:
        return {name: getattr(self, name) for name in NUTRIENT_FIELDS}


class NutritionRecord(BaseModel):
    product_id: int
    revision: int
    barcode: str | None = None
    basis_quantity: Decimal
    basis_unit: BasisUnit
    serving_size_quantity: Decimal | None = None
    serving_size_unit: str | None = None
    nutrients: Nutrients
    allergens: Allergens = Field(default_factory=dict)
    source: NutritionSource | None = None
    updated_by: int | None = None


class NutritionProposeRequest(BaseModel):
    product_id: int
    expected_revision: int | None = None
    barcode: str | None = None
    basis: NutritionBasis
    nutrients: Nutrients
    allergens: Allergens = Field(default_factory=dict)
    source: NutritionSource = Field(default_factory=NutritionSource)
    note: str | None = None
    origin: str = "mcp"


class NutritionUpsertRequest(BaseModel):
    expected_revision: int | None = None
    barcode: str | None = None
    basis: NutritionBasis
    nutrients: Nutrients
    allergens: Allergens = Field(default_factory=dict)
    source: NutritionSource = Field(default_factory=lambda: NutritionSource(type=SourceType.MANUAL))
    note: str | None = None
    origin: str = "web"


class NutritionProposalView(BaseModel):
    id: int
    product_id: int
    expected_revision: int | None
    barcode: str | None
    status: ProposalStatus
    conflict_reason: str | None
    payload: NutritionProposeRequest
    created_by: int | None


class NutritionRevisionView(BaseModel):
    id: int
    product_id: int
    revision: int
    barcode: str | None
    basis_quantity: Decimal
    basis_unit: BasisUnit
    nutrients: Nutrients
    allergens: Allergens = Field(default_factory=dict)
    origin: str
    review_status: str
    change_summary: str | None
    actor_id: int | None


class NutritionEvidenceView(BaseModel):
    id: int
    product_id: int
    revision: int
    current_revision: bool
    source_type: str
    photo_path: str | None
    external_url: str | None
    file_url: str | None
    barcode: str | None
    notes: str | None
    contributor_id: int | None
    created_at: datetime


class NutritionEvidenceReference(BaseModel):
    """Attach a file uploaded earlier (`nutrition/<name>`) or an external web address."""

    model_config = ConfigDict(extra="forbid")

    source_type: SourceType = SourceType.PACKAGING_LABEL
    photo_path: str | None = None
    external_url: str | None = None
    barcode: str | None = None
    notes: str | None = None
