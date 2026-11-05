from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import List


DATETIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"


class OfferType(Enum):
    BaseGame = "BASE_GAME"


class Status(Enum):
    Active = "ACTIVE"


@dataclass
class Seller:
    id: str
    name: str


@dataclass
class TotalPrice:
    discountPrice: int
    originalPrice: int
    voucherDiscount: int
    discount: int
    currencyCode: str
    currenyInfo: dict[str, int]
    fmtPrice: dict[str, str]


@dataclass
class Price:
    totalPrice: TotalPrice
    lineOffers: List[None]


@dataclass
class EpicGamesStore_dto:
    title: str
    id: int
    namespace: str
    description: str
    effectiveDate: datetime
    offerType: OfferType
    expiryDate: datetime | None
    viewableDate: datetime
    status: Status
    isCodeRedemptionOnly: bool
    keyImages: List
    seller: Seller
    productSlug: str
    urlSlug: str
    url: None
    items: List
    customAttributes: List
    categories: List
    tags: List
    offerMappings: None
    price: Price
    promotions: dict[str, List]
    # def __init__(
    #     self,
    #     title: str,
    #     id: int,
    #     namespace: str,
    #     description: str,
    #     effectiveDate: datetime,
    #     offerType: OfferType,
    #     expiryDate: datetime | None,
    #     viewableDate: datetime,
    #     status: Status,
    #     isCodeRedemptionOnly: bool,
    #     keyImages: List,
    #     seller: dict,
    #     productSlug: str,
    #     urlSlug: str,
    #     url: None,
    #     items: List,
    #     customAttributes: List,
    #     categories: List,
    #     tags: List,
    #     offerMappings: None,
    #     price: dict,
    #     promotions: dict[str, List],
    #     *args,
    #     **kwargs,
    # ):
    #     self.id: int = id
    #     self.title: str = title
    #     self.description: str = description
    #     self.seller: Seller = Seller(**seller)

    #     self.status: Status = status

    #     self.namespace: str = namespace

    #     self.offerType: OfferType = offerType

    #     self.effectiveDate: Optional[datetime] = self._process_strdatetime(
    #         effectiveDate
    #     )
    #     self.expiryDate: Optional[datetime] = self._process_strdatetime(expiryDate)
    #     self.viewableDate: Optional[datetime] = self._process_strdatetime(viewableDate)

    #     self.isCodeRedemptionOnly: bool = isCodeRedemptionOnly
    #     self.keyImages: List = keyImages
    #     self.productSlug: str = productSlug
    #     self.urlSlug: str = urlSlug
    #     self.url: None = url
    #     self.items: List = items
    #     self.customAttributes: List = customAttributes
    #     self.categories: List = categories
    #     self.tags: List = tags
    #     self.offerMappings: None = offerMappings
    #     self.price: Price = Price(**price)
    #     self.promotions: dict[str, List] = promotions

    @staticmethod
    def _process_strdatetime(str_datetime: str | datetime | None) -> datetime | None:
        if isinstance(str_datetime, str):
            return datetime.strptime(str_datetime, DATETIME_FORMAT).replace(
                tzinfo=timezone.utc
            )
        return str_datetime

    def get_current_price(self) -> float:
        discount_price: int = self.price.totalPrice.discountPrice
        decimals: int = self.price.totalPrice.currenyInfo.get("decimals", 0)
        return discount_price / pow(10, decimals)

    def __str__(self) -> str:
        return f"Game: {self.title}, from {self.seller.name} at {self.get_current_price()}$"
