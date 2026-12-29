export interface ProductItem {
  id: string;
  sku: string;
  name: string;
  category: string;
  price: number;
  stock: number;
  restockDate: string;
  available: boolean;
  updatedAt: string;
}
