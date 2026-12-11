# =====================================================================
# Herbal-Guard Smart Box (รุ่น B) — โค้ด MicroPython สำหรับบอร์ด IPST-WiFi
# ใช้ได้ทันทีบน microBlock IDE (โหมด Python) หรือ Thonny IDE
# บันทึกชื่อไฟล์เป็น main.py ลงบนบอร์ด เพื่อให้ทำงานอัตโนมัติทันทีเมื่อเสียบไฟ 5V
# =====================================================================

from machine import Pin, I2C, PWM
import time
import dht
import ssd1306

# --- 1. กำหนดขาพอร์ตมาตรฐานของบอร์ด IPST-WiFi (INEX / สสวท.) ---
PIN_DHT11   = 5    # พอร์ตดิจิทัล 3 ขา IO5  -> เซ็นเซอร์ DHT11 (สีฟ้า)
PIN_SERVO   = 19   # พอร์ตดิจิทัล 3 ขา IO19 -> เซอร์โว SG90 เปิด-ปิดบานเกล็ด
PIN_FAN     = 23   # พอร์ตดิจิทัล 3 ขา IO23 -> โมดูลรีเลย์ขับพัดลม 5V
PIN_BUZZER  = 25   # ลำโพงเปียโซออนบอร์ด IO25 (บางล็อตใช้ IO26)
PIN_SW1     = 0    # ปุ่มกด SW1 ออนบอร์ด IO0 (กดค้างเพื่อทดสอบพัดลมหน้างาน)
PIN_LED_OB  = 18   # LED ออนบอร์ด IO18
PIN_LED_RED = 32   # LED สีแดงภายนอก IO32 (สถานะกำลังไล่ไอน้ำ)
PIN_LED_GRN = 33   # LED สีเขียวภายนอก IO33 (สถานะปลอดภัย < 60% RH)

# --- 2. ค่าเกณฑ์ควบคุมแบบ Hysteresis (ปรับแก้ตามผลทดลองตอนที่ 2) ---
RH_FAN_ON   = 70   # ความชื้นเกิน 70% RH -> เปิดพัดลม 5V + บานเกล็ด 90°
RH_SAFE     = 60   # ความชื้น <= 60% RH  -> โซนปลอดภัยยับยั้งเชื้อรา
TEMP_HOT    = 38   # อุณหภูมิเกิน 38°C  -> ไล่ไอน้ำร้อนออกก่อน

# หากโมดูลรีเลย์ 5V เป็นแบบ Active LOW (สั่ง 0 = ติด) ให้เปลี่ยนเป็น True
RELAY_ACTIVE_LOW = False

# --- 3. ตั้งค่าอุปกรณ์ ---
i2c = I2C(0, scl=Pin(22), sda=Pin(21))
display = ssd1306.SSD1306_I2C(128, 64, i2c)  # จอ OLED 0.96" ออนบอร์ด

sensor  = dht.DHT11(Pin(PIN_DHT11))
fan_pin = Pin(PIN_FAN, Pin.OUT)
sw1     = Pin(PIN_SW1, Pin.IN, Pin.PULL_UP)

led_ob  = Pin(PIN_LED_OB, Pin.OUT)
led_red = Pin(PIN_LED_RED, Pin.OUT)
led_grn = Pin(PIN_LED_GRN, Pin.OUT)

servo  = PWM(Pin(PIN_SERVO), freq=50)        # เซอร์โวทำงานที่ 50 Hz
buzzer = PWM(Pin(PIN_BUZZER), freq=2000, duty=0)

safe_beeped = False


def set_fan(on):
    """สั่งเปิด/ปิดพัดลม 5V ผ่านรีเลย์"""
    if RELAY_ACTIVE_LOW:
        fan_pin.value(0 if on else 1)
    else:
        fan_pin.value(1 if on else 0)


def set_servo_angle(angle):
    """หมุนเซอร์โว SG90 ไปที่องศาที่ต้องการ (0 - 180 องศา)"""
    # ESP32 PWM 10-bit (0..1023) ที่ 50Hz: 0° ≈ 26..40, 180° ≈ 115..125
    duty = int(40 + (angle / 180.0) * 75)
    servo.duty(duty)


def beep(freq=2000, duration=0.2):
    """ส่งเสียงแจ้งเตือนจากลำโพง Buzzer ออนบอร์ด"""
    buzzer.freq(freq)
    buzzer.duty(512)
    time.sleep(duration)
    buzzer.duty(0)


def show_oled(rh, temp, fan_on, angle, status_text):
    """แสดงผลบนจอ OLED 0.96 นิ้ว ออนบอร์ดของ IPST-WiFi"""
    display.fill(0)
    display.text("IPST-WiFi Smart", 0, 0, 1)
    display.text("RH: {}%  T: {}C".format(rh, temp), 0, 18, 1)
    display.text("FAN:{} SRV:{}".format("ON " if fan_on else "OFF", angle), 0, 34, 1)
    display.text(status_text, 0, 50, 1)
    display.show()


# --- เริ่มต้นระบบ ---
set_fan(False)
set_servo_angle(0)
beep(1800, 0.1)

# --- 4. ลูปการทำงานหลัก (Closed-Loop Control) ---
while True:
    manual_test = (sw1.value() == 0)  # กดปุ่ม SW1 เพื่อทดสอบพัดลมให้กรรมการดูสด

    try:
        sensor.measure()
        rh   = sensor.humidity()
        temp = sensor.temperature()

        # รีเซ็ตหลอดไฟก่อนอัปเดตสถานะ
        led_red.value(0)
        led_ob.value(0)
        led_grn.value(0)

        if manual_test or (rh > RH_FAN_ON) or (temp > TEMP_HOT):
            # ระยะที่ 1: ไล่ไอน้ำร้อนอัตโนมัติ
            fan_on = True
            angle = 90
            status_text = "STAGE 1: VENTING"
            led_red.value(1)
            safe_beeped = False

        elif rh > RH_SAFE:
            # ระยะที่ 2ก: พัดลมหยุด บานเกล็ดปิด ให้ขวดน้ำเกลือ Cold Trap ทำงาน
            fan_on = False
            angle = 0
            status_text = "STAGE 2: COOLING"
            led_ob.value(1)
            safe_beeped = False

        else:
            # ระยะที่ 2ข: โซนปลอดภัย <= 60% RH คุมแห้งด้วยซองชีวภาพ
            fan_on = False
            angle = 0
            status_text = "SAFE: MOLD-FREE"
            led_grn.value(1)
            if not safe_beeped:
                beep(2200, 0.2)  # ส่งเสียงแจ้งเตือน 1 ครั้งเมื่อเข้าโซนปลอดภัย
                safe_beeped = True

        set_fan(fan_on)
        set_servo_angle(angle)
        show_oled(rh, temp, fan_on, angle, status_text)
        print("RH={}%, T={}C, FAN={}, SRV={}, {}".format(rh, temp, fan_on, angle, status_text))

    except OSError:
        # ป้องกันบอร์ดค้างหาก DHT11 อ่านค่าพลาดชั่วคราว
        display.fill(0)
        display.text("DHT11 Read Error", 0, 24, 1)
        display.text("Retrying...", 0, 40, 1)
        display.show()
        print("DHT11 read error, retrying...")

    time.sleep(5)  # อ่านค่าทุก 5 วินาทีเพื่อประหยัดพลังงาน Power Bank
