# import sqlite3

# conn = sqlite3.connect('instance/stock.db')

# cursor = conn.cursor()

# cursor.execute("""
# ALTER TABLE stock_movement
# ADD COLUMN manual_remark VARCHAR(255)
# """)

# conn.commit()
# conn.close()

# print("Database updated successfully!")