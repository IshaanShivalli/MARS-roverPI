#include "AFMotor.h"

// Adafruit Motor Shield V1
AF_DCMotor motor1(1);
AF_DCMotor motor2(2);
AF_DCMotor motor3(3);
AF_DCMotor motor4(4);

// Speed settings
int Speed = 150;
int turnSpeed = 190;

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50);

  Stop();

  Serial.println("ROVER_READY");
}

void loop() {

  if (Serial.available() > 0) {

    String command = Serial.readStringUntil('\n');
    command.trim();
    command.toUpperCase();

    Serial.print("Received: ");
    Serial.println(command);

    if (command == "F") {
      forword();
      Serial.println("Moving Forward");
    }

    else if (command == "B") {
      backword();
      Serial.println("Moving Backward");
    }

    else if (command == "L") {
      turnLeft();
      Serial.println("Turning Left");
    }

    else if (command == "R") {
      turnRight();
      Serial.println("Turning Right");
    }

    else if (command == "S") {
      Stop();
      Serial.println("Motors Stopped");
    }

    else if (command.startsWith("V:")) {

      Speed = command.substring(2).toInt();
      Speed = constrain(Speed, 0, 255);

      Serial.print("Speed Set To: ");
      Serial.println(Speed);
    }

    else {
      Serial.println("Invalid Command");
    }
  }
}

// Set speed for all motors
void setAllSpeeds(int s) {
  motor1.setSpeed(s);
  motor2.setSpeed(s);
  motor3.setSpeed(s);
  motor4.setSpeed(s);
}

// Forward
void forword() {
  setAllSpeeds(Speed);

  motor1.run(FORWARD);
  motor2.run(BACKWARD);
  motor3.run(BACKWARD);
  motor4.run(FORWARD);
}

// Backward
void backword() {
  setAllSpeeds(Speed);

  motor1.run(BACKWARD);
  motor2.run(FORWARD);
  motor3.run(FORWARD);
  motor4.run(BACKWARD);
}

// Right
void turnRight() {
  setAllSpeeds(turnSpeed);

  motor1.run(BACKWARD);
  motor2.run(FORWARD);
  motor3.run(BACKWARD);
  motor4.run(FORWARD);
}

// Left
void turnLeft() {
  setAllSpeeds(turnSpeed);

  motor1.run(FORWARD);
  motor2.run(BACKWARD);
  motor3.run(FORWARD);
  motor4.run(BACKWARD);
}

// Stop
void Stop() {
  motor1.run(RELEASE);
  motor2.run(RELEASE);
  motor3.run(RELEASE);
  motor4.run(RELEASE);
}