package com.qamobilester.fixture

import android.app.Activity
import android.app.AlertDialog
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

class MainActivity : Activity() {
    private lateinit var status: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val scroll = ScrollView(this)
        val form = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(48, 96, 48, 96)
            id = R.id.form
        }
        scroll.addView(form)
        val title = TextView(this).apply { text = "QA Mobilester fixture"; textSize = 26f }
        val username = EditText(this).apply {
            id = R.id.username_input; hint = "Email"; contentDescription = "username_input"
            inputType = InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
        }
        val password = EditText(this).apply {
            id = R.id.password_input; hint = "Password"; contentDescription = "password_input"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        }
        status = TextView(this).apply {
            id = R.id.status_label; text = "Ready"; contentDescription = "status_label"; textSize = 20f
        }
        val login = Button(this).apply {
            id = R.id.login_button; text = "Log in"; contentDescription = "login_button"
            setOnClickListener {
                val valid = username.text.isNotBlank() && password.text.isNotBlank()
                status.text = if (valid) "Welcome" else "Enter credentials"
                AlertDialog.Builder(this@MainActivity).setMessage(status.text).setPositiveButton("OK", null).show()
            }
        }
        val submit = Button(this).apply {
            id = R.id.submit_button; text = "Submit"; contentDescription = "submit_button"
            setOnClickListener { status.text = "Submitted" }
        }
        val delayed = Button(this).apply {
            text = "Load delayed content"
            setOnClickListener {
                status.text = "Loading"
                Handler(Looper.getMainLooper()).postDelayed({ status.text = "Delayed content ready" }, 1500)
            }
        }
        val rows = (1..20).map { index -> TextView(this).apply { text = "Dynamic row $index"; textSize = 18f } }
        listOf(title, username, password, login, submit, status, delayed).forEach { form.addView(it) }
        rows.forEach(form::addView)
        setContentView(scroll)
    }
}
