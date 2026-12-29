#include "llvm/IR/Function.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/PassManager.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Passes/PassPlugin.h"
#include "llvm/Support/raw_ostream.h"

using namespace llvm;

// PASS 1: Analyze the program
struct MyAnalysisPass : PassInfoMixin<MyAnalysisPass> {
    PreservedAnalyses run(
        Function &F, FunctionAnalysisManager &) {

        unsigned Count = 0;
        unsigned Blocks = 0;

        for (auto &BB : F) {
            Blocks++;

            for (auto &I : BB) {
                Count++;
            }
        }

        outs() << "\nFunction: " << F.getName() << "\n";
        outs() << "Basic blocks: " << Blocks << "\n";
        outs() << "Instructions: " << Count << "\n";

        return PreservedAnalyses::all();
    }
};

// PASS 2: Optimize simple arithmetic
struct MyOptimizationPass : PassInfoMixin<MyOptimizationPass> {
    PreservedAnalyses run(
        Function &F, FunctionAnalysisManager &) {

        bool Changed = false;

        for (auto &BB : F) {
            for (auto It = BB.begin(); It != BB.end();) {
                Instruction *I = &*It++;

                auto *BO = dyn_cast<BinaryOperator>(I);
                if (!BO || !BO->getType()->isIntegerTy())
                    continue;

                Value *X = BO->getOperand(0);
                Value *Y = BO->getOperand(1);

                auto *C0 = dyn_cast<ConstantInt>(X);
                auto *C1 = dyn_cast<ConstantInt>(Y);

                Value *Replacement = nullptr;

                if (BO->getOpcode() == Instruction::Add) {
                    if (C1 && C1->isZero())
                        Replacement = X;
                    else if (C0 && C0->isZero())
                        Replacement = Y;
                }

                if (BO->getOpcode() == Instruction::Mul) {
                    if (C1 && C1->isOne())
                        Replacement = X;
                    else if (C0 && C0->isOne())
                        Replacement = Y;
                }

                if (Replacement) {
                    BO->replaceAllUsesWith(Replacement);
                    BO->eraseFromParent();
                    Changed = true;
                }
            }
        }

        outs() << "Custom optimization completed.\n";

        return Changed ? PreservedAnalyses::none()
                       : PreservedAnalyses::all();
    }
};

// Register both passes with LLVM
extern "C" LLVM_ATTRIBUTE_WEAK
PassPluginLibraryInfo llvmGetPassPluginInfo() {
    return {
        LLVM_PLUGIN_API_VERSION,
        "MyCustomPasses",
        "1.0",
        [](PassBuilder &PB) {
            PB.registerPipelineParsingCallback(
                [](StringRef Name,
                   FunctionPassManager &FPM,
                   ArrayRef<PassBuilder::PipelineElement>) {

                    if (Name == "mypa") {
                        FPM.addPass(MyAnalysisPass());
                        return true;
                    }

                    if (Name == "myopt") {
                        FPM.addPass(MyOptimizationPass());
                        return true;
                    }

                    return false;
                });
        }
    };
}

