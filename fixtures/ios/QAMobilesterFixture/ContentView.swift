import SwiftUI

@main
struct QAMobilesterFixtureApp: App {
    var body: some Scene {
        WindowGroup { ContentView() }
    }
}

struct ContentView: View {
    @State private var username = ""
    @State private var password = ""
    @State private var status = "Ready"
    @State private var showDialog = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 18) {
                    Text("QA Mobilester fixture").font(.title)
                    TextField("Email", text: $username)
                        .textFieldStyle(.roundedBorder)
                        .accessibilityIdentifier("username_input")
                    SecureField("Password", text: $password)
                        .textFieldStyle(.roundedBorder)
                        .accessibilityIdentifier("password_input")
                    Button("Log in") {
                        status = username.isEmpty || password.isEmpty ? "Enter credentials" : "Welcome"
                        showDialog = true
                    }
                    .accessibilityIdentifier("login_button")
                    Button("Submit") { status = "Submitted" }
                        .accessibilityIdentifier("submit_button")
                    Text(status).accessibilityIdentifier("status_label")
                    Button("Load delayed content") {
                        status = "Loading"
                        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { status = "Delayed content ready" }
                    }
                    ForEach(1...20, id: \.self) { index in
                        Text("Dynamic row \(index)")
                    }
                }
                .padding(32)
                .accessibilityIdentifier("form")
            }
            .alert(status, isPresented: $showDialog) { Button("OK") {} }
        }
    }
}
