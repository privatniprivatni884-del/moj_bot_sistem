from src.models.child import Promotion, PromotionService


def test_promotion_model_columns():
    promo = Promotion(
        owner_id=1,
        title="Letnja akcija",
        description="10% na šišanje",
        start_date=__import__("datetime").date(2026, 8, 1),
        end_date=__import__("datetime").date(2026, 8, 31),
        discount_type="percent",
        discount_value=10.0,
        is_active=True,
    )
    assert promo.discount_type == "percent"
    assert promo.discount_value == 10.0


def test_promotion_service_association_columns():
    ps = PromotionService(promotion_id=1, service_id=2)
    assert ps.promotion_id == 1
    assert ps.service_id == 2
