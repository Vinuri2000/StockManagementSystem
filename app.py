from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_from_directory
from database import db, Product, Sale, SaleItem, StockMovement
from datetime import datetime
import os
from werkzeug.utils import secure_filename
from pytz import timezone
import json
from datetime import datetime
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here-change-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///stock.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

db.init_app(app)


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# ---------------------- DASHBOARD ----------------------
@app.route('/')
def index():
    total_products = Product.query.count()
    low_stock_products = Product.query.filter(Product.lorry_quantity < 10).count()
    total_items = db.session.query(
    db.func.sum(Product.warehouse_quantity + Product.lorry_quantity)).scalar() or 0
    total_sales_amount = db.session.query(db.func.sum(Sale.final_amount)).scalar() or 0

    colombo = timezone("Asia/Colombo")
    today = datetime.now(colombo).date()

    total_sales_amount_today = db.session.query(func.sum(Sale.final_amount))\
        .filter(func.date(Sale.sale_date) == today)\
        .scalar() or 0

    recent_sales = Sale.query.order_by(Sale.sale_date.desc()).all()
    colombo = timezone("Asia/Colombo")
    for sale in recent_sales:
        sale.local_time = sale.sale_date.astimezone(colombo)

    return render_template(
        'index.html',
        total_products=total_products,
        low_stock_products=low_stock_products,
        total_items=total_items,
        recent_sales=recent_sales,
        total_sales_amount=total_sales_amount,
        total_sales_amount_today=total_sales_amount_today
    )


# ---------------------- PRODUCTS ----------------------
@app.route('/products')
def products():
    all_products = Product.query.all()
    return render_template('products.html', products=all_products)


@app.route('/add_product', methods=['GET', 'POST'])
def add_product():
    if request.method == 'POST':
        try:
            name = request.form.get('name', '')
            description = request.form.get('description', '')
            price = float(request.form.get('price', 0) or 0)
            discount_type = request.form.get('discount_type')
            raw_discount = request.form.get('discount_value', '0')

            try:
                if discount_type == "percent":
                    discount_value = float(raw_discount.replace('%', '') or 0)
                elif discount_type == "fixed":
                    discount_value = float(raw_discount or 0)
                else:
                    discount_value = 0.0
            except ValueError:
                discount_value = 0.0

            category = request.form.get('category', '')
            sku = request.form.get('sku', '').strip()
            if not sku:
                flash("SKU cannot be empty!", "danger")
                return redirect(url_for('add_product'))
            
            barcode = request.form.get('barcode', '')

            image_path = None
            if 'image' in request.files:
                file = request.files['image']
                if file and file.filename != '' and allowed_file(file.filename):
                    filename = secure_filename(file.filename)
                    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
                    file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                    file.save(file_path)
                    image_path = filename

            new_product = Product(
                name=name,
                description=description,
                price=price,
                quantity=0,  # always start with 0
                category=category,
                sku=sku,
                barcode=barcode,
                image_path=image_path,
                discount_type=discount_type,
                discount_value=discount_value
            )

            db.session.add(new_product)
            db.session.commit()
            flash('Product added successfully!', 'success')
            return redirect(url_for('products'))
        except IntegrityError:
            db.session.rollback()
            flash("SKU already exists. Please use a unique SKU.", "danger")

        except Exception as e:
            db.session.rollback()
            flash("Something went wrong while adding the product.", "danger")

    return render_template('add_product.html')


@app.route('/update_product/<int:product_id>', methods=['GET', 'POST'])
def update_product(product_id):
    product = Product.query.get_or_404(product_id)

    if request.method == 'POST':
        try:
            product.name = request.form.get('name', product.name)
            product.description = request.form.get('description', product.description)
            product.price = float(request.form.get('price', product.price) or product.price)
            product.category = request.form.get('category', product.category)
            product.sku = request.form.get('sku', product.sku)
            product.barcode = request.form.get('barcode', product.barcode)

            if 'image' in request.files:
                file = request.files['image']
                if file and file.filename != '' and allowed_file(file.filename):
                    if product.image_path:
                        old_path = os.path.join(app.config['UPLOAD_FOLDER'], product.image_path)
                        if os.path.exists(old_path):
                            os.remove(old_path)

                    filename = secure_filename(file.filename)
                    file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                    file.save(file_path)
                    product.image_path = filename

            db.session.commit()
            flash('Product updated successfully!', 'success')
            return redirect(url_for('products'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating product: {str(e)}', 'danger')

    return render_template('update_product.html', product=product)


@app.route('/delete_product/<int:product_id>')
def delete_product(product_id):
    product = Product.query.get_or_404(product_id)

    try:
        if product.image_path:
            image_path = os.path.join(app.config['UPLOAD_FOLDER'], product.image_path)
            if os.path.exists(image_path):
                os.remove(image_path)

        db.session.delete(product)
        db.session.commit()
        flash('Product deleted successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting product: {str(e)}', 'danger')

    return redirect(url_for('products'))


# ---------------------- SALES ----------------------
@app.route('/sales', methods=['GET', 'POST'])
def sales():
    if request.method == 'POST':
        try:
            customer_name = request.form.get('customer_name', 'Walk-in Customer')
            customer_email = request.form.get('customer_email', '')
            customer_phone = request.form.get('customer_phone', '')
            payment_method = request.form.get('payment_method', 'Cash')

            cart_json = request.form.get('cart_data')
            if not cart_json:
                flash('No items in cart!', 'danger')
                return redirect(url_for('sales'))

            try:
                cart = json.loads(cart_json)
            except Exception:
                flash('Invalid cart data!', 'danger')
                return redirect(url_for('sales'))

            if not isinstance(cart, list) or len(cart) == 0:
                flash('No items in cart!', 'danger')
                return redirect(url_for('sales'))

            total_amount = 0.0
            total_discount = 0.0
            cart_items = []

            for entry in cart:
                pid = int(entry.get('product_id'))
                qty = int(entry.get('quantity', 0))
                unit_price = float(entry.get('unit_price', 0) or 0)

                product = Product.query.get(pid)
                if not product:
                    flash(f'Product with id {pid} not found!', 'danger')
                    return redirect(url_for('sales'))

                if product.lorry_quantity < qty:
                    flash(f'Insufficient lorry stock for {product.name}!', 'danger')
                    return redirect(url_for('sales'))

                base_total = unit_price * qty
                discount_value = 0.0

                d_type = entry.get('discountType')
                if d_type == 'percent':
                    pct = float(entry.get('discountPercent', 0) or 0)
                    discount_value = base_total * (pct / 100.0)
                elif d_type == 'fixed':
                    fixed = float(entry.get('discountFixed', 0) or 0)
                    discount_value = min(fixed, base_total)

                item_total_after_discount = base_total - discount_value

                total_amount += base_total
                total_discount += discount_value

                cart_items.append({
                    'product_id': pid,
                    'quantity': qty,
                    'unit_price': unit_price,
                    'base_total': base_total,
                    'discount': discount_value,
                    'total_price': item_total_after_discount,
                    'product': product
                })

            final_amount = total_amount - total_discount

            new_sale = Sale(
                customer_name=customer_name,
                customer_email=customer_email,
                customer_phone=customer_phone,
                total_amount=total_amount,
                discount_amount=total_discount,
                final_amount=final_amount,
                payment_method=payment_method
            )

            db.session.add(new_sale)
            db.session.flush()

            for item in cart_items:
                sale_item = SaleItem(
                    sale_id=new_sale.id,
                    product_id=item['product_id'],
                    quantity=item['quantity'],
                    unit_price=item['unit_price'],
                    total_price=item['total_price']
                )
                db.session.add(sale_item)

                prod = Product.query.get(item['product_id'])
                prod.lorry_quantity -= item['quantity']

            db.session.commit()
            flash('Sale completed successfully!', 'success')
            return redirect(url_for('view_invoice', sale_id=new_sale.id))

        except Exception as e:
            db.session.rollback()
            flash(f'Error processing sale: {str(e)}', 'danger')
            return redirect(url_for('sales'))

    products = Product.query.all()

    total_sales_amount = db.session.query(db.func.sum(Sale.final_amount)).scalar() or 0

    all_sales = Sale.query.order_by(Sale.sale_date.desc()).all()
    colombo = timezone("Asia/Colombo")
    for sale in all_sales:
        sale.local_time = sale.sale_date.astimezone(colombo)

    return render_template(
        'sales.html',
        products=products,
        sales=all_sales,
        total_sales_amount=total_sales_amount
    )


# ---------------------- VIEW INVOICE ----------------------
@app.route('/invoice/<int:sale_id>')
def view_invoice(sale_id):
    sale = Sale.query.get_or_404(sale_id)

    colombo = timezone("Asia/Colombo")
    sale.local_time = sale.sale_date.astimezone(colombo)

    return render_template('invoice.html', sale=sale)


# ---------------------- DELETE INVOICE (Manager Only) ----------------------
@app.route('/delete_invoice/<int:sale_id>', methods=['GET', 'POST'])
def delete_invoice(sale_id):
    next_url = request.args.get("next")

    if request.method == 'POST':
        password = request.form.get('password')

        if password == "Manager123":
            sale = Sale.query.get_or_404(sale_id)

            sale_items = SaleItem.query.filter_by(sale_id=sale_id).all()

            # Restore stock
            for item in sale_items:
                product = Product.query.get(item.product_id)
                if product:
                    product.lorry_quantity += item.quantity

            # Delete sale items
            SaleItem.query.filter_by(sale_id=sale_id).delete()
            db.session.delete(sale)
            db.session.commit()

            flash("Invoice deleted successfully!", "success")

            if next_url:
                return redirect(next_url)
            return redirect(url_for('index'))

        flash("Invalid Manager Password!", "danger")
        return redirect(url_for('delete_invoice', sale_id=sale_id, next=next_url))

    return render_template('confirm_delete.html', sale_id=sale_id, next_url=next_url)


# ---------------------- API ----------------------
@app.route('/api/products')
def api_products():
    products = Product.query.all()
    return jsonify([
        {
            'id': product.id,
            'name': product.name,
            'price': product.price,
            'quantity': product.lorry_quantity,
            'image': product.image_path,
            'sku': product.sku,
            'discount_type': product.discount_type,
            'discount_value': product.discount_value

        } for product in products
    ])


@app.route('/api/low_stock')
def api_low_stock():
    low_stock_products = Product.query.filter(Product.lorry_quantity < 10).all()
    return jsonify([
        {
            'id': product.id,
            'name': product.name,
            'quantity': product.lorry_quantity,
            'price': product.price
        } for product in low_stock_products
    ])


@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


# ---------------------- ALL SALES LIST ----------------------
@app.route('/all_sales')
def all_sales():
    sales = Sale.query.order_by(Sale.sale_date.desc()).all()

    colombo = timezone("Asia/Colombo")
    for sale in sales:
        sale.local_time = sale.sale_date.astimezone(colombo)

    return render_template('all_sales.html', sales=sales)

@app.route("/item-sales")
def item_sales():
    items = (
        db.session.query(SaleItem, Sale, Product)
        .join(Sale, SaleItem.sale_id == Sale.id)
        .join(Product, SaleItem.product_id == Product.id)
        .order_by(Sale.sale_date.desc())
        .all()
    )

    colombo = timezone("Asia/Colombo")
    results = []

    for item, sale, product in items:
        results.append({
            "sale_id": sale.id,
            "category": product.category,
            "product_name": product.name,
            "sku": product.sku,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "total_price": item.total_price,
            "date": sale.sale_date.astimezone(colombo)
        })

    return render_template("item_sales.html", items=results)


@app.route('/manage_lorry', methods=['GET', 'POST'])
def manage_lorry():
    products = Product.query.all()

    if request.method == 'POST':
        try:
            product_id = int(request.form.get('product_id'))
            qty = int(request.form.get('added_quantity', 0))
            action_type = request.form.get('action_type')

            manual_remark = request.form.get('manual_remark', '').strip()

            product = Product.query.get(product_id)

            if not product:
                flash("Product not found!", "danger")
                return redirect(url_for('manage_lorry'))

            if qty <= 0:
                flash("Enter a valid quantity!", "danger")
                return redirect(url_for('manage_lorry'))

            # 🔥 OLD VALUES
            old_wh = product.warehouse_quantity
            old_lr = product.lorry_quantity
            old_total = old_wh + old_lr

            # ✅ ADD TO LORRY
            if action_type == 'add':
                if product.warehouse_quantity < qty:
                    flash("Not enough warehouse stock!", "danger")
                    return redirect(url_for('manage_lorry'))

                product.warehouse_quantity -= qty
                product.lorry_quantity += qty

                source = "warehouse"
                destination = "lorry"
                change = qty
                comment = "Transferred to lorry"

            # ✅ REMOVE FROM LORRY
            elif action_type == 'remove':
                if product.lorry_quantity < qty:
                    flash("Not enough lorry stock!", "danger")
                    return redirect(url_for('manage_lorry'))

                product.lorry_quantity -= qty
                product.warehouse_quantity += qty

                source = "lorry"
                destination = "warehouse"
                change = qty
                comment = "Returned to warehouse"

            # 🔥 NEW VALUES
            new_wh = product.warehouse_quantity
            new_lr = product.lorry_quantity
            new_total = new_wh + new_lr

            movement = StockMovement(
                product_id=product_id,
                change_amount=change,
                movement_type="transfer",
                source=source,
                destination=destination,
                comment=comment,
                manual_remark=manual_remark,

                old_warehouse=old_wh,
                old_lorry=old_lr,
                old_total=old_total,

                new_warehouse=new_wh,
                new_lorry=new_lr,
                new_total=new_total
            )

            db.session.add(movement)
            db.session.commit()

            flash(f"Stock transferred successfully for {product.name}!", "success")

        except Exception as e:
            db.session.rollback()
            flash(f"Error updating stock: {str(e)}", "danger")

        return redirect(url_for('manage_lorry'))

    return render_template('manage_lorry.html', products=products)

@app.route('/manage_warehouse', methods=['GET', 'POST'])
def manage_warehouse():
    products = Product.query.all()

    if request.method == 'POST':
        try:
            product_id = int(request.form.get('product_id'))
            added_qty = int(request.form.get('added_quantity', 0))
            action_type = request.form.get('action_type')

            manual_remark = request.form.get('manual_remark', '').strip()

            product = Product.query.get(product_id)

            if not product:
                flash("Product not found!", "danger")
                return redirect(url_for('manage_warehouse'))

            if added_qty <= 0:
                flash("Enter a valid quantity!", "danger")
                return redirect(url_for('manage_warehouse'))

            # 🔥 OLD VALUES
            old_wh = product.warehouse_quantity
            old_lr = product.lorry_quantity
            old_total = old_wh + old_lr

            # ✅ ADD STOCK
            if action_type == "add":
                product.warehouse_quantity += added_qty

                comment = "Manual warehouse stock addition"

                source = "external"
                destination = "warehouse"

                change = added_qty

            # ✅ REMOVE STOCK
            elif action_type == "remove":
                if product.warehouse_quantity < added_qty:
                    flash("Not enough warehouse stock!", "danger")
                    return redirect(url_for('manage_warehouse'))

                product.warehouse_quantity -= added_qty

                comment = "Manual warehouse stock removal"

                source = "warehouse"
                destination = "external"

                change = -added_qty

            # 🔥 NEW VALUES
            new_wh = product.warehouse_quantity
            new_lr = product.lorry_quantity
            new_total = new_wh + new_lr

            # 🔥 SAVE MOVEMENT
            movement = StockMovement(
                product_id=product_id,
                change_amount=change,
                movement_type=action_type,
                source=source,
                destination=destination,
                comment=comment,
                manual_remark=manual_remark,

                old_warehouse=old_wh,
                old_lorry=old_lr,
                old_total=old_total,

                new_warehouse=new_wh,
                new_lorry=new_lr,
                new_total=new_total
            )

            db.session.add(movement)
            db.session.commit()

            flash(f"Warehouse stock updated for {product.name}!", "success")

        except Exception as e:
            db.session.rollback()
            flash(f"Error updating stock: {str(e)}", "danger")

        return redirect(url_for('manage_warehouse'))

    return render_template('manage_warehouse.html', products=products)

@app.route('/manage_stock')
def manage_stock():
    return render_template('manage_stock.html')


# ---------------------- DB INIT ----------------------
def create_tables():
    with app.app_context():
        db.create_all()
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

@app.route('/transfer_stock', methods=['POST'])
def transfer_stock():
    product_id = int(request.form.get('product_id'))
    qty = int(request.form.get('quantity'))

    product = Product.query.get(product_id)

    if product.warehouse_quantity < qty:
        flash("Not enough warehouse stock!", "danger")
        return redirect(url_for('manage_warehouse'))

    product.warehouse_quantity -= qty
    product.lorry_quantity += qty

    db.session.commit()
    flash("Stock moved to lorry!", "success")

    return redirect(url_for('manage_warehouse'))


@app.route('/stock_history')
def stock_history():
    movements = (
    db.session.query(StockMovement, Product)
    .join(Product, StockMovement.product_id == Product.id)
    .order_by(StockMovement.created_at.desc())
    .all()
)
    return render_template('stock_history.html', movements=movements)


if __name__ == '__main__':
    create_tables()
    app.run(debug=True)
